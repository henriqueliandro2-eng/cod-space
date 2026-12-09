# 📁 _PAINEL_DIREITO_/Ias/agentes/ias_handlers.py
"""
_HandlersMixin — handlers dos protocolos HEN-* e resolução de [VER:].

Extraído de painel_ia.py para reduzir o tamanho do arquivo principal.
PainelIA herda este mixin e ganha todos os métodos abaixo via self.

Métodos expostos:
  _executar_ferramentas      → HEN-CRIAR / HEN-DELETAR / HEN-LER / HEN-LISTAR / HEN-EDITAR / HEN-EXEC
  _patch_em_disco            → HEn-PATCH em arquivo fechado (BUG-PATCH-01)
  _aplicar_edicao_cirurgica  → HEn-PATCH no editor aberto (QTextCursor)
  _processar_hen_run        → HEn-RUN via RunOutputWidget (terminal de saída)
  _processar_hen_pwsh       → HEn-PWSH via RunOutputWidget (PowerShell/servidor)
  _processar_hen_del        → HEn-DEL com confirmação
  _processar_hen_git        → HEn-GIT
  _processar_hen_exec       → HEn-EXEC — edição em lote com sandbox Python (duas camadas)
  _instalar_pacote_pip       → botão pip rápido
  _processar_hen_pip        → HEn-PIP via terminal PowerShell + registra em hen_packages.json
  _resolver_ver              → substitui [VER: arquivo] no texto da mensagem
  _resolver_ver_resposta     → injeta conteúdo de [VER:] no histórico e re-chama IA
"""
import os
import pathlib
import subprocess
import ast
import re
from typing import TYPE_CHECKING

from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers
from _NUCLEO_.contratos import CapabilityUnavailable
from .._regexes import (
    _RE_VER,
    _RE_CIRURGICO,
    _RE_HEN_PIP,
    _RE_HEN_RUN,
    _RE_HEN_PWSH,
    _RE_HEN_DEL,
    _RE_HEN_GIT,
    _RE_FERR_CRIAR,
    _RE_FERR_DELETAR,
    _RE_FERR_LER,
    _RE_FERR_LISTAR,
    _RE_FERR_EDITAR,
    _RE_HEN_EXEC,
    _RE_PIP_MENTION,
)
from ..ferramentas.ias_leitor import conteudo_arquivo


class _HandlersMixin:
    """Mixin puro (sem QObject). Requer self com atributos de PainelIA."""

    if TYPE_CHECKING:
        # Implementado pelo _OrquestradorMixin, que é irmão deste mixin em
        # PainelIA. A declaração só existe para o verificador estático.
        def _resultado_ferramenta_async(self, resultado: str) -> None: ...

    # Compatibilidade com o formato de chamadas que alguns modelos emitem
    # quando recebem um histórico exportado com tool_call_start/tool_call_end.
    # O formato oficial da IDE continua sendo HEN-*, mas essas leituras não
    # podem ficar expostas como texto no chat sem serem executadas.
    _RE_CHAMADA_LEGADA = re.compile(
        r"\b(heim_list_files|hen_list_files|list_files|"
        r"heim_read_file|hen_read_file|read_file|"
        r"heim_write_file|hen_write_file|write_file|"
        r"heim_edit_file|hen_edit_file|edit_file|"
        r"apply_patch|replace_in_file|update_file)\s*\((.*?)\)",
        re.IGNORECASE | re.DOTALL,
    )
    _FERRAMENTAS_LEGADAS_LISTAR = {
        "heim_list_files", "hen_list_files", "list_files",
    }
    _FERRAMENTAS_LEGADAS_LER = {
        "heim_read_file", "hen_read_file", "read_file",
    }
    _FERRAMENTAS_LEGADAS_ESCREVER = {
        "heim_write_file", "hen_write_file", "write_file",
    }
    _FERRAMENTAS_LEGADAS_EDITAR = {
        "heim_edit_file", "hen_edit_file", "edit_file",
        "apply_patch", "replace_in_file", "update_file",
    }

    def _atualizar_arvore_host(self, raiz=None):
        host = getattr(self, "_host", None)
        if host is None:
            return CapabilityUnavailable(
                "refresh_file_tree", "O host do núcleo não foi conectado."
            )
        resultado = host.refresh_file_tree(str(raiz) if raiz else None)
        if isinstance(resultado, CapabilityUnavailable):
            log.info(
                "ias_handlers.py",
                "_atualizar_arvore_host",
                resultado.message,
            )
        return resultado

    @classmethod
    def _extrair_chamadas_legadas(cls, resposta: str) -> list[tuple[str, str]]:
        """Extrai chamadas textuais sem cortar strings que contenham ``)``."""
        nome_re = re.compile(
            r"\b(heim_list_files|hen_list_files|list_files|"
            r"heim_read_file|hen_read_file|read_file|"
            r"heim_write_file|hen_write_file|write_file|"
            r"heim_edit_file|hen_edit_file|edit_file|"
            r"apply_patch|replace_in_file|update_file)\s*\(",
            re.IGNORECASE,
        )
        chamadas: list[tuple[str, str]] = []
        for match in nome_re.finditer(resposta):
            inicio = match.end()
            profundidade = 1
            quote: str | None = None
            escapado = False
            fim = inicio
            for indice in range(inicio, len(resposta)):
                caractere = resposta[indice]
                if quote is not None:
                    if escapado:
                        escapado = False
                    elif caractere == "\\":
                        escapado = True
                    elif caractere == quote:
                        quote = None
                    continue
                if caractere in ("'", '"'):
                    quote = caractere
                elif caractere == "(":
                    profundidade += 1
                elif caractere == ")":
                    profundidade -= 1
                    if profundidade == 0:
                        fim = indice
                        break
            if profundidade == 0:
                chamadas.append((match.group(1), resposta[inicio:fim]))
        return chamadas

    def _processar_chamadas_legadas(self, resposta: str) -> bool:
        """Executa chamadas textuais de leitura/listagem e injeta seus resultados.

        Alguns provedores devolvem o protocolo ``read_file(path=...)`` como
        texto em vez de usar HEN-LER. Sem esta ponte, a IA afirma que chamou
        uma ferramenta, mas a IDE apenas exibe a chamada.
        """
        raiz = getattr(self, "_raiz", None)
        if raiz is None:
            return False

        chamadas = self._extrair_chamadas_legadas(resposta)
        if not chamadas:
            return False

        from ..ferramentas import ias_ferramentas as _ft

        resultados: list[str] = []
        executou = False
        for nome_raw, argumentos_raw in chamadas:
            nome = nome_raw.lower()
            try:
                arvore = ast.parse(
                    f"_f({argumentos_raw})",
                    mode="eval",
                ).body
                argumentos = {
                    kw.arg: ast.literal_eval(kw.value)
                    for kw in arvore.keywords
                    if kw.arg
                }
                pos_args = [
                    ast.literal_eval(arg)
                    for arg in arvore.args
                ]
                caminho = (
                    argumentos.get("path")
                    or argumentos.get("file_path")
                    or argumentos.get("filename")
                )
                if caminho is None and pos_args:
                    caminho = pos_args[0]
                if not isinstance(caminho, str) or not caminho.strip():
                    raise ValueError("argumento path ausente ou inválido")
                caminho = caminho.strip()

                # O formato legado costuma trazer o caminho absoluto do
                # projeto. Converte-o para relativo antes de chamar a API
                # segura, que rejeita absolutos por padrão.
                alvo = pathlib.Path(caminho)
                if alvo.is_absolute():
                    try:
                        caminho = str(alvo.resolve().relative_to(raiz.resolve()))
                    except ValueError:
                        raise ValueError("caminho fora da raiz do projeto")

                if nome in self._FERRAMENTAS_LEGADAS_LISTAR:
                    pill = self._chat.iniciar_ferramenta("LISTAR", caminho)
                    resultado = _ft.listar_diretorio(raiz, caminho)
                    texto = resultado.get("listagem", resultado.get("erro", ""))
                elif nome in self._FERRAMENTAS_LEGADAS_LER:
                    pill = self._chat.iniciar_ferramenta("LER", caminho)
                    resultado = _ft.ler_arquivo(raiz, caminho)
                    texto = resultado.get("conteudo", resultado.get("erro", ""))
                elif nome in self._FERRAMENTAS_LEGADAS_ESCREVER:
                    conteudo = next(
                        (
                            argumentos[chave]
                            for chave in ("content", "contents", "text")
                            if chave in argumentos
                        ),
                        None,
                    )
                    if conteudo is None and len(pos_args) > 1:
                        conteudo = pos_args[1]
                    if not isinstance(conteudo, str):
                        raise ValueError(
                            "argumento content/text ausente ou inválido"
                        )
                    pill = self._chat.iniciar_ferramenta("CRIAR", caminho)
                    resultado = _ft.criar_arquivo(raiz, caminho, conteudo)
                    texto = (
                        f"arquivo escrito: {caminho}"
                        if resultado.get("ok")
                        else resultado.get("erro", "")
                    )
                else:
                    antes = next(
                        (
                            argumentos[chave]
                            for chave in ("old", "before", "de", "search")
                            if chave in argumentos
                        ),
                        None,
                    )
                    depois = next(
                        (
                            argumentos[chave]
                            for chave in ("new", "after", "para", "replace")
                            if chave in argumentos
                        ),
                        None,
                    )
                    if antes is None and len(pos_args) > 1:
                        antes = pos_args[1]
                    if depois is None and len(pos_args) > 2:
                        depois = pos_args[2]
                    if not isinstance(antes, str) or not isinstance(depois, str):
                        raise ValueError(
                            "argumentos old/new (ou before/after) ausentes ou inválidos"
                        )
                    pill = self._chat.iniciar_ferramenta("EDITAR", caminho)
                    resultado = _ft.editar_arquivo(raiz, caminho, antes, depois)
                    texto = (
                        f"arquivo editado: {caminho}"
                        if resultado.get("ok")
                        else resultado.get("erro", "")
                    )

                ok = bool(resultado.get("ok"))
                pill.concluir(ok, caminho)
                if ok and nome in (
                    self._FERRAMENTAS_LEGADAS_ESCREVER
                    | self._FERRAMENTAS_LEGADAS_EDITAR
                ):
                    self._atualizar_arvore_host(raiz)
                resultados.append(
                    f"[RESULTADO FERRAMENTA {nome}: {caminho}]\n{texto}"
                )
                executou = True
            except Exception as exc:
                resultados.append(f"[ERRO FERRAMENTA {nome}]\n{exc}")

        if not executou:
            return False

        self.historico_chat.append({
            "role": "assistant",
            "content": "\n\n".join(resultados),
        })
        return True

    # ── Ferramentas autônomas: HEN-CRIAR / HEN-DELETAR / HEN-LER / HEN-LISTAR / HEN-EDITAR ──

    def _executar_ferramentas(self, texto: str) -> None:
        """
        Detecta e executa blocos HEN-CRIAR, HEN-DELETAR, HEN-LER e HEN-RUN
        na resposta completa da IA. Chamado em _on_fim() após _aplicar_edicao_cirurgica().
        """
        from ..ferramentas import ias_ferramentas as _ft

        raiz = getattr(self, "_raiz", None)
        if raiz is None:
            log.erro("ias_handlers.py", "_executar_ferramentas",
                     "self._raiz é None — operações de ferramenta ignoradas")
            return

        # ── HEN-CRIAR ──────────────────────────────────────────────────────
        for caminho_raw, conteudo in _RE_FERR_CRIAR.findall(texto):
            caminho = caminho_raw.strip()
            self._set_status("mdi.head-cog", "Executando...", "E")
            pill = self._chat.iniciar_ferramenta("CRIAR", caminho)
            res = _ft.criar_arquivo(raiz, caminho, conteudo)
            self._registrar_resultado_ferramenta(res)
            if res["ok"]:
                pill.concluir(True, res['caminho'])
                self._atualizar_arvore_host(raiz)
                # ── Checa imports do arquivo criado ──────────────────────────
                if caminho.endswith(".py"):
                    for _pkg in _ft.checar_imports_faltando(conteudo, raiz):
                        self._chat.add_pip_btn(_pkg)
            else:
                pill.concluir(False, res['erro'])
                self.historico_chat.append({
                    "role": "assistant",
                    "content": f"[ERRO HEN-CRIAR: {caminho}] {res['erro']} — revise o caminho ou conteúdo e tente novamente.",
                })
                self._iniciar_ia()

        # ── HEN-DELETAR ─────────────────────────────────────────────────────
        for caminho_raw in _RE_FERR_DELETAR.findall(texto):
            caminho = caminho_raw.strip()
            self._set_status("mdi.head-cog", "Executando...", "E")
            from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup
            if not HenPopup.confirmar(
                "Confirmar exclusão",
                f"A IA quer excluir o arquivo:<br><br><code>{caminho}</code>",
                informativo="Um backup será criado antes da exclusão.",
                parent=self,
            ):
                self._chat.append_mensagem(
                    "sistema", f"Exclusão de '{caminho}' cancelada."
                )
                continue
            pill = self._chat.iniciar_ferramenta("DELETAR", caminho)
            res = _ft.deletar_arquivo(raiz, caminho)
            self._registrar_resultado_ferramenta(res)
            if res["ok"]:
                pill.concluir(True, caminho)
                self._atualizar_arvore_host(raiz)
            else:
                pill.concluir(False, res['erro'])
                self.historico_chat.append({
                    "role": "assistant",
                    "content": f"[ERRO HEN-DELETAR: {caminho}] {res['erro']} — verifique se o arquivo existe e tente novamente.",
                })
                self._iniciar_ia()

        # ── HEN-LER ─────────────────────────────────────────────────────────
        for caminho_raw in _RE_FERR_LER.findall(texto):
            caminho = caminho_raw.strip()
            pill = self._chat.iniciar_ferramenta("LER", caminho)
            res = _ft.ler_arquivo(raiz, caminho)
            self._registrar_resultado_ferramenta(res)
            if res["ok"]:
                conteudo_lido = res["conteudo"]
                pill.concluir(True, caminho)
                self.historico_chat.append({
                    "role": "assistant",
                    "content": f"[CONTEÚDO: {caminho}]\n{conteudo_lido}",
                })
                log.info("ias_handlers.py", "_executar_ferramentas",
                         f"HEN-LER: {caminho} injetado no histórico")
                self._ler_consecutivo += 1
                if self._ler_consecutivo > 5:
                    self._ler_consecutivo = 0
                    self._chat.append_mensagem(
                        "sistema",
                        "⚠ Limite de leituras consecutivas (5) atingido. Reformule a pergunta.",
                    )
                    return
                # A barreira encerra o despacho e relança a IA com este conteúdo.
            else:
                pill.concluir(False, res['erro'])

        # ── HEN-LISTAR ───────────────────────────────────────────────────────
        for pasta_raw in _RE_FERR_LISTAR.findall(texto):
            pasta = pasta_raw.strip()
            pill = self._chat.iniciar_ferramenta("LISTAR", pasta)
            res = _ft.listar_diretorio(raiz, pasta)
            self._registrar_resultado_ferramenta(res)
            if res["ok"]:
                pill.concluir(True, pasta)
                self.historico_chat.append({
                    "role": "assistant",
                    "content": f"[LISTAGEM: {pasta}]\n{res['listagem']}",
                })
                log.info("ias_handlers.py", "_executar_ferramentas",
                         f"HEN-LISTAR: {pasta} injetado no histórico")
                self._ler_consecutivo += 1
                if self._ler_consecutivo > 5:
                    self._ler_consecutivo = 0
                    self._chat.append_mensagem(
                        "sistema",
                        "⚠ Limite de leituras consecutivas (5) atingido. Reformule a pergunta.",
                    )
                    return
                # A barreira encerra o despacho e relança a IA com esta listagem.
            else:
                pill.concluir(False, res['erro'])

        # ── HEN-EDITAR ──────────────────────────────────────────────────────
        for caminho_raw, de, para in _RE_FERR_EDITAR.findall(texto):
            caminho = caminho_raw.strip()
            self._set_status("mdi.head-cog", "Executando...", "E")
            pill = self._chat.iniciar_ferramenta("EDITAR", caminho)
            res = _ft.editar_arquivo(raiz, caminho, de, para)
            self._registrar_resultado_ferramenta(res)
            if res["ok"]:
                pill.concluir(True, caminho)
                self._atualizar_arvore_host(raiz)
                # ── Checa imports do arquivo editado ─────────────────────────
                if caminho.endswith(".py"):
                    _lido = _ft.ler_arquivo(raiz, caminho)
                    if _lido["ok"]:
                        for _pkg in _ft.checar_imports_faltando(_lido["conteudo"], raiz):
                            self._chat.add_pip_btn(_pkg)
            else:
                self._editar_consecutivo += 1
                pill.concluir(False, res['erro'])
                if self._editar_consecutivo >= 3:
                    self._editar_consecutivo = 0
                    self._chat.append_mensagem(
                        "sistema",
                        "⚠ Limite de edições consecutivas (3) atingido. "
                        "A IA entrou em loop tentando editar o mesmo arquivo. "
                        "Reformule o pedido ou abra o arquivo no editor."
                    )
                else:
                    self.historico_chat.append({
                        "role": "assistant",
                        "content": (
                            f"[ERRO HEN-EDITAR: {caminho}] {res['erro']} — "
                            "o trecho <<<DE>>> precisa ser copiado EXATAMENTE como está no arquivo "
                            "(espaços, tabs, quebras de linha incluídos). "
                            f"Use HEN-LER: {caminho} para reler o arquivo antes de tentar de novo. "
                            f"Tentativa {self._editar_consecutivo}/3."
                        ),
                    })
                    self._iniciar_ia()

        # ── HEn-EXEC ────────────────────────────────────────────────────────
        self._processar_hen_exec(texto)

    # ── Edição cirúrgica no editor aberto (HEn-PATCH) ───────────────────────

    def _patch_em_disco(
        self, arquivo_alvo: str, antes: str, depois: str
    ) -> "pathlib.Path | None":
        """BUG-PATCH-01: aplica HEN-PATCH diretamente em disco quando o arquivo-alvo
        não está aberto no editor. Busca o arquivo a partir de self._raiz.
        Retorna o caminho completo se aplicou com sucesso, ou None se falhou."""
        if not self._raiz:
            return None
        from ..ferramentas import ias_ferramentas as _ft
        # Tenta resolução direta e depois busca recursiva
        _candidatos = [
            pathlib.Path(arquivo_alvo),
            pathlib.Path(pathlib.Path(arquivo_alvo).name),
        ]
        # Busca recursiva pelo nome do arquivo na raiz do projeto
        _nome = pathlib.Path(arquivo_alvo).name
        for _c in self._raiz.rglob(_nome):
            try:
                _rel = _c.resolve().relative_to(self._raiz.resolve())
            except ValueError:
                continue
            if _rel not in _candidatos:
                _candidatos.append(_rel)
        for _caminho_rel in _candidatos:
            try:
                _caminho = _ft._resolver_seguro(self._raiz, str(_caminho_rel))
            except (ValueError, PermissionError):
                continue
            if not _caminho.is_file():
                continue
            try:
                conteudo = _caminho.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            if antes not in conteudo:
                continue
            _res = _ft.editar_arquivo(self._raiz, str(_caminho.relative_to(self._raiz.resolve())),
                                       antes, depois)
            if not _res.get("ok"):
                log.erro("ias_handlers.py", "_patch_em_disco",
                         f"Falha ao escrever {_caminho}: {_res.get('error')}")
                return None
            log.ok("ias_handlers.py", "_patch_em_disco",
                   f"HEN-PATCH aplicado em disco: {_caminho}")
            return _caminho
        return None

    # ⚠️  função grande (93 linhas)
    def _aplicar_edicao_cirurgica(self, resposta: str) -> bool:
        """Detecta blocos HEN-PATCH na resposta e aplica no editor aberto.

        Cada edição vai para o stack de undo do editor (Ctrl+Z funciona).
        Retorna True se ao menos uma edição foi aplicada.
        """
        matches = _RE_CIRURGICO.findall(resposta)
        if not matches:
            return False

        host = getattr(self, "_host", None)
        aplicados = 0
        for arquivo_alvo, antes_raw, depois_raw in matches:
            arquivo_alvo = arquivo_alvo.strip()
            antes  = antes_raw.strip()
            depois = depois_raw.strip()

            pill = self._chat.iniciar_ferramenta("PATCH", arquivo_alvo)

            file_path = getattr(self, "_arquivo_ativo", None) or ""
            nome_aberto = pathlib.Path(file_path).name if file_path else ""
            resultado_editor = None
            alvo_aberto = bool(
                file_path
                and nome_aberto.casefold()
                == pathlib.Path(arquivo_alvo).name.casefold()
            )
            if alvo_aberto and host is not None:
                resultado_editor = host.apply_editor_patch(
                    file_path, antes, depois
                )
                if resultado_editor is None:
                    aplicados += 1
                    pill.concluir(
                        True, f"'{arquivo_alvo}' atualizado no editor; Ctrl+Z desfaz."
                    )
                    self._registrar_resultado_ferramenta({
                        "ok": True,
                        "tool": "PATCH",
                        "path": arquivo_alvo,
                        "summary": "Arquivo atualizado via HEN-PATCH",
                    })
                    continue

            # Se o arquivo não está aberto, ou o editor não está ativo no
            # perfil, aplica pelo resolver seguro da própria IA.
            caminho_disco = self._patch_em_disco(arquivo_alvo, antes, depois)
            if caminho_disco:
                if host is not None:
                    resultado_abertura = host.open_file(str(caminho_disco))
                    if isinstance(resultado_abertura, CapabilityUnavailable):
                        self._chat.append_mensagem(
                            "sistema", resultado_abertura.message
                        )
                aplicados += 1
                pill.concluir(
                    True, f"'{arquivo_alvo}' atualizado em disco."
                )
                self._registrar_resultado_ferramenta({
                    "ok": True,
                    "tool": "PATCH",
                    "path": arquivo_alvo,
                    "summary": "Arquivo atualizado via HEN-PATCH",
                })
            else:
                detalhe = (
                    resultado_editor.message
                    if isinstance(resultado_editor, CapabilityUnavailable)
                    else "arquivo ou trecho original não encontrado"
                )
                pill.concluir(
                    False,
                    f"'{arquivo_alvo}' não foi alterado: {detalhe}. "
                    f"Editor ativo: '{nome_aberto or '(nenhum)'}'.",
                )

        return aplicados > 0

    # ── HEN-RUN via RunOutputWidget ─────────────────────────────────────────
    # Executa o comando no terminal de saída (aba "IA › Run") em vez de poluir
    # o chat com cada linha. O chat recebe apenas ▶ início e ✅/❌ fim.

    def _processar_hen_run(self, resposta: str) -> None:
        """Solicita execução ao host, com confirmação e terminal opcional."""
        matches = _RE_HEN_RUN.findall(resposta)
        if not matches:
            return

        for cmd_raw in matches:
            cmd = cmd_raw.strip().rstrip("]`").strip()
            if not cmd:
                continue
            comandos = getattr(self, "_hen_run_comandos_turno", set())
            chave_cmd = cmd.casefold()
            if chave_cmd in comandos:
                self._chat.append_mensagem(
                    "sistema",
                    f"Execução repetida bloqueada neste turno: <code>{cmd}</code>",
                )
                continue
            comandos.add(chave_cmd)

            pill = self._chat.iniciar_ferramenta("RUN", cmd)
            task = diagnostico_workers.nova_task(
                "RUN",
                turn_id=getattr(self, "_diag_turn_id", None),
                pipeline_stage="RUN",
                project_root=getattr(self, "_raiz", None),
            )
            diagnostico_workers.start_requested(
                task, "RUN", getattr(self, "_diag_turn_id", None),
                source="hen_run", command_chars=len(cmd),
            )

            if not self._ferramenta_async_iniciada():
                return

            def _ao_terminar(code, saida, _cmd=cmd, _pill=pill, _task=task,
                             _turn=getattr(self, "_diag_turn_id", None)):
                diagnostico_workers.event(
                    "RESULT_EMITTED" if code == 0 else "ERROR",
                    task=_task,
                    component="RUN",
                    turn_id=_turn,
                    pipeline_stage="RUN",
                    return_code=code,
                    command_chars=len(_cmd),
                    output_chars=len(saida),
                )
                diagnostico_workers.event(
                    "RUN_EXIT",
                    task=_task,
                    component="RUN",
                    turn_id=_turn,
                    pipeline_stage="RUN",
                    return_code=code,
                )
                _pill.concluir(code == 0, f"código {code}")
                if getattr(self, "_run_cancelado", False):
                    self._resultado_ferramenta_async(
                        f"[RESULTADO HEN-RUN: {_cmd}]\n"
                        f"Código de saída: {code}\n(cancelado pelo usuário)"
                    )
                    return
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-RUN: {_cmd}]\n"
                    f"Código de saída: {code}\n{saida}"
                )

            host = getattr(self, "_host", None)
            resultado = (
                host.run_project_command(
                    cmd,
                    shell="shell",
                    label="IA › Run",
                    on_finished=_ao_terminar,
                )
                if host is not None
                else CapabilityUnavailable(
                    "run_project_command", "O host do núcleo não foi conectado."
                )
            )
            if isinstance(resultado, CapabilityUnavailable):
                pill.concluir(False, resultado.message)
                self._chat.append_mensagem("sistema", resultado.message)
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-RUN: {cmd}]\n{resultado.message}"
                )

    # ── Execução PowerShell por contrato do núcleo ────────────────────────────

    def _processar_hen_pwsh(self, resposta: str) -> None:
        """Solicita PowerShell ao host, com confirmação por comando."""
        matches = _RE_HEN_PWSH.findall(resposta)
        if not matches:
            return

        for cmd_raw in matches:
            cmd = cmd_raw.strip()
            if not cmd:
                continue

            pill = self._chat.iniciar_ferramenta("PWSH", cmd)
            task = diagnostico_workers.nova_task(
                "PWSH",
                turn_id=getattr(self, "_diag_turn_id", None),
                pipeline_stage="PWSH",
                project_root=getattr(self, "_raiz", None),
            )
            diagnostico_workers.start_requested(
                task, "PWSH", getattr(self, "_diag_turn_id", None),
                source="hen_pwsh", command_chars=len(cmd),
            )

            if not self._ferramenta_async_iniciada():
                return

            def _ao_terminar_pwsh(code, saida, _cmd=cmd, _pill=pill,
                                  _task=task,
                                  _turn=getattr(self, "_diag_turn_id", None)):
                diagnostico_workers.event(
                    "RESULT_EMITTED" if code == 0 else "ERROR",
                    task=_task,
                    component="PWSH",
                    turn_id=_turn,
                    pipeline_stage="PWSH",
                    return_code=code,
                    command_chars=len(_cmd),
                    output_chars=len(saida),
                )
                diagnostico_workers.event(
                    "RUN_EXIT",
                    task=_task,
                    component="PWSH",
                    turn_id=_turn,
                    pipeline_stage="PWSH",
                    return_code=code,
                )
                _pill.concluir(code == 0, f"código {code}")
                if getattr(self, "_run_cancelado", False):
                    self._resultado_ferramenta_async(
                        f"[RESULTADO HEN-PWSH: {_cmd}]\n"
                        f"Código de saída: {code}\n(cancelado pelo usuário)"
                    )
                    return
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PWSH: {_cmd}]\n"
                    f"Código de saída: {code}\n{saida}"
                )

            host = getattr(self, "_host", None)
            resultado = (
                host.run_project_command(
                    cmd,
                    shell="powershell",
                    label="IA › PowerShell",
                    on_finished=_ao_terminar_pwsh,
                )
                if host is not None
                else CapabilityUnavailable(
                    "run_project_command", "O host do núcleo não foi conectado."
                )
            )
            if isinstance(resultado, CapabilityUnavailable):
                pill.concluir(False, resultado.message)
                self._chat.append_mensagem("sistema", resultado.message)
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PWSH: {cmd}]\n{resultado.message}"
                )

    # ── HEn-EXEC — edição em lote com sandbox Python ─────────────────────────

    def _processar_hen_exec(self, resposta: str) -> None:
        """
        Detecta blocos HEn-EXEC na resposta e executa cada script com sandbox.

        Fluxo por bloco
        ───────────────
        1. Validação estática via AST (Camada 1) — rejeita antes de rodar.
        2. Execução com open() / Path.write_* interceptados (Camada 2).
        3. Backup automático de cada arquivo tocado antes de escrever.
        4. Log em .hen/ia/exec_log.jsonl.
        5. Pill colapsável no chat com resultado — script nunca aparece na tela.
        """
        if not getattr(self, "_raiz", None):
            return

        matches = _RE_HEN_EXEC.findall(resposta)
        if not matches:
            return

        from ..ferramentas import ias_ferramentas as _ft

        raiz = self._raiz
        self._set_status("mdi.head-cog", "Executando...", "E")

        for script_raw in matches:
            script = script_raw.strip()
            if not script:
                continue

            pill = self._chat.iniciar_ferramenta("EXEC", script[:44])
            task = diagnostico_workers.nova_task(
                "EXEC",
                turn_id=getattr(self, "_diag_turn_id", None),
                pipeline_stage="EXEC",
                project_root=raiz,
            )
            diagnostico_workers.start_requested(
                task, "EXEC", getattr(self, "_diag_turn_id", None),
                source="hen_exec",
            )
            res = _ft.executar_exec(raiz, script)

            if res["ok"]:
                n        = len(res["arquivos"])
                arquivos = res["arquivos"]
                if n == 0:
                    detalhe = "nenhum arquivo alterado"
                elif n == 1:
                    detalhe = f"1 arquivo: {arquivos[0]}"
                else:
                    detalhe = f"{n} arquivos: " + ", ".join(arquivos[:5])
                    if n > 5:
                        detalhe += f" (+{n - 5})"

                stdout = res.get("stdout", "").strip()
                pill.concluir(True, detalhe, stdout[:500] if stdout else "")
                self._registrar_resultado_ferramenta({
                    "ok": True,
                    "tool": "EXEC",
                    "path": "",
                    "summary": detalhe,
                })
                diagnostico_workers.event(
                    "RESULT_EMITTED",
                    task=task,
                    component="EXEC",
                    turn_id=getattr(self, "_diag_turn_id", None),
                    pipeline_stage="EXEC",
                    files_count=n,
                    stdout_chars=len(stdout),
                )

                # Atualiza painel de arquivos se houve escrita
                if n > 0:
                    self._atualizar_arvore_host(raiz)

            else:
                erro = res.get("erro", "erro desconhecido")
                pill.concluir(False, erro)
                self._registrar_resultado_ferramenta({
                    "ok": False,
                    "tool": "EXEC",
                    "path": "",
                    "summary": "Falha no HEN-EXEC",
                    "error": erro,
                })
                diagnostico_workers.event(
                    "ERROR",
                    task=task,
                    component="EXEC",
                    turn_id=getattr(self, "_diag_turn_id", None),
                    pipeline_stage="EXEC",
                    error=erro,
                )
                self.historico_chat.append({
                    "role": "assistant",
                    "content": (
                        f"[ERRO HEN-EXEC] {erro}\n"
                        "Revise o script: verifique caminhos (devem ser relativos à raiz), "
                        "imports permitidos e sintaxe Python. Tente novamente."
                    ),
                })
                self._iniciar_ia()
            diagnostico_workers.event(
                "RUN_EXIT",
                task=task,
                component="EXEC",
                turn_id=getattr(self, "_diag_turn_id", None),
                pipeline_stage="EXEC",
                files_count=len(res.get("arquivos", [])),
            )

    # ── Deleção de arquivo via HEn-DEL ──────────────────────────────────────

    def _processar_hen_del(self, resposta: str) -> None:
        """Detecta HEn-DEL: caminho na resposta, pede confirmação e deleta o arquivo."""
        if not self._raiz:
            return
        matches = _RE_HEN_DEL.findall(resposta)
        if not matches:
            return
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup
        from ..ferramentas import ias_ferramentas as _ft
        for rel in matches:
            rel = rel.strip()
            try:
                alvo = _ft._resolver_seguro(self._raiz, rel)
            except (ValueError, PermissionError):
                self._chat.append_mensagem("sistema", f"❌ HEN-DEL: caminho fora da raiz: '{rel}'.")
                continue
            if not alvo.exists():
                # Tenta pelo nome do arquivo
                for ap in list(self._arquivos_projeto.keys()):
                    if pathlib.Path(ap).name.lower() == pathlib.Path(rel).name.lower():
                        try:
                            alvo = _ft._resolver_seguro(
                                self._raiz,
                                str(pathlib.Path(ap).resolve().relative_to(self._raiz.resolve())),
                            )
                            break
                        except (ValueError, PermissionError):
                            continue
            if not alvo.exists():
                self._chat.append_mensagem("sistema", f"❌ HEn-DEL: '{rel}' não encontrado.")
                continue
            if not HenPopup.confirmar(
                "Deletar arquivo?",
                f"A IA quer deletar o arquivo:<br><br><code>{alvo}</code>",
                informativo="Um backup será criado em .hen/backups/ antes de deletar.",
                parent=self,
            ):
                self._chat.append_mensagem("sistema", f"⚠ Deleção de '{rel}' cancelada.")
                continue
            # Pill criada APÓS confirmação do usuário
            pill = self._chat.iniciar_ferramenta("DEL", rel)
            rel_alvo = str(alvo.relative_to(self._raiz.resolve()))
            res = _ft.deletar_arquivo(self._raiz, rel_alvo)
            pill.concluir(
                bool(res.get("ok")),
                res.get("summary") if res.get("ok") else res.get("error", ""),
            )
            if res.get("ok"):
                self._atualizar_arvore_host(self._raiz)
                self._registrar_resultado_ferramenta({
                    "ok": True,
                    "tool": "DEL",
                    "path": rel,
                    "summary": "Arquivo deletado com sucesso",
                })
            else:
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-DEL: {rel}]\nFalha: {res.get('error', '')}"
                )

    # ── Operações git via HEn-GIT ────────────────────────────────────────────

    def _processar_hen_git(self, resposta: str) -> None:
        """Solicita operações Git ao host, que exige confirmação explícita."""
        if not self._raiz:
            return
        matches = _RE_HEN_GIT.findall(resposta)
        if not matches:
            return
        for cmd_raw in matches:
            comando = cmd_raw.strip()
            if not comando:
                continue
            if not comando.lower().startswith("git"):
                comando = "git " + comando
            comando = re.sub(
                r"\b(restore|checkout|add|clean)\.([ \t&|;]|$)",
                r"\1 .\2",
                comando,
            )
            pill = self._chat.iniciar_ferramenta("GIT", comando)
            if not self._ferramenta_async_iniciada():
                return

            def _ao_terminar(code, saida, _cmd=comando, _pill=pill):
                _pill.concluir(code == 0, f"código {code}")
                if code == 0 and self._raiz:
                    partes = _cmd.split()
                    try:
                        from COMPARTILHADO_.versionamento import (
                            registrar_commit,
                            registrar_push,
                        )
                        if "commit" in partes:
                            mensagem = re.search(
                                r'-m\s+"([^"]+)"|-m\s+\'([^\']+)\'', _cmd
                            )
                            texto = (
                                next(g for g in mensagem.groups() if g is not None)
                                if mensagem else "Commit via IA"
                            )
                            registrar_commit(str(self._raiz), texto)
                        elif "push" in partes and "tag" not in partes:
                            registrar_push(str(self._raiz))
                    except Exception as exc:
                        log.aviso(
                            "ias_handlers.py",
                            "_processar_hen_git",
                            f"não foi possível registrar a operação Git: {exc}",
                        )
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-GIT: {_cmd}]\n"
                    f"Código de saída: {code}\n{saida}"
                )

            host = getattr(self, "_host", None)
            resultado = (
                host.run_git_command(command=comando, on_finished=_ao_terminar)
                if host is not None
                else CapabilityUnavailable(
                    "run_git_command", "O host do núcleo não foi conectado."
                )
            )
            if isinstance(resultado, CapabilityUnavailable):
                pill.concluir(False, resultado.message)
                self._chat.append_mensagem("sistema", resultado.message)
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-GIT: {comando}]\n{resultado.message}"
                )

    # ── Instalação de pacote via HEN-PIP ─────────────────────────────────────

    def _instalar_pacote_pip(self, pacote: str) -> None:
        """Chamado pelo botão pip rápido no chat — instala um pacote diretamente."""
        resposta_fake = f"HEn-PIP: {pacote}"
        self._processar_hen_pip(resposta_fake)

    def _processar_hen_pip(self, resposta: str) -> None:
        """Instala pacotes na venv do projeto por meio do contrato do núcleo."""
        matches = _RE_HEN_PIP.findall(resposta)
        if not matches:
            return

        import html

        host = getattr(self, "_host", None)
        for pacote_raw in matches:
            pacote = pacote_raw.strip()
            if not pacote:
                continue
            if host is None:
                resultado = CapabilityUnavailable(
                    "install_project_package",
                    "O host do núcleo não foi conectado ao motor de IA.",
                )
                self._chat.append_mensagem("sistema", resultado.message)
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PIP: {pacote}]\n{resultado.message}"
                )
                continue

            instalado = host.package_installed(pacote)
            if isinstance(instalado, CapabilityUnavailable):
                self._chat.append_mensagem(
                    "sistema", html.escape(instalado.message)
                )
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PIP: {pacote}]\n{instalado.message}"
                )
                continue

            if instalado:
                self._chat.append_mensagem(
                    "sistema",
                    f"ℹ️ O pacote <code>{html.escape(pacote)}</code> já está "
                    "na venv do projeto.",
                )
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PIP: {pacote}]\n"
                    "Pacote já instalado; nenhuma ação foi executada."
                )
                continue

            pill = self._chat.iniciar_ferramenta("PIP", pacote)
            if not self._ferramenta_async_iniciada():
                return

            def _ao_terminar_pip(
                codigo: int,
                saida: str,
                _pacote=pacote,
                _pill=pill,
            ):
                sucesso = codigo == 0
                resumo = saida.strip() or f"código de saída {codigo}"
                _pill.concluir(sucesso, resumo[-1000:])
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PIP: {_pacote}]\n"
                    f"Código de saída: {codigo}\n{saida}"
                )

            resultado = host.install_project_package(
                pacote, on_finished=_ao_terminar_pip
            )
            if isinstance(resultado, CapabilityUnavailable):
                pill.concluir(False, resultado.message)
                self._chat.append_mensagem(
                    "sistema", html.escape(resultado.message)
                )
                self._resultado_ferramenta_async(
                    f"[RESULTADO HEN-PIP: {pacote}]\n{resultado.message}"
                )

    # ── Resolução de [VER: arquivo] ───────────────────────────────────────────

    def _resolver_ver(self, texto: str) -> str:
        matches = _RE_VER.findall(texto)
        if not matches or not self._raiz:
            return texto

        extras = []
        for rel in matches:
            rel = rel.strip()
            abs_path = str(self._raiz / rel)
            conteudo = self._arquivos_projeto.get(abs_path)
            if not conteudo:
                for ap, ct in self._arquivos_projeto.items():
                    if pathlib.Path(ap).name == pathlib.Path(rel).name:
                        conteudo = ct
                        break
            if not conteudo:
                conteudo = conteudo_arquivo(abs_path)
            extras.append(f"\n[Conteúdo de {rel}]\n```\n{conteudo}\n```")

        return texto + "\n" + "\n".join(extras)

    def _resolver_ver_resposta(self, resposta: str) -> bool:
        matches = _RE_VER.findall(resposta)
        if not matches or not self._raiz:
            return False

        partes, nomes = [], []
        for rel in matches:
            rel = rel.strip()
            abs_path = str(self._raiz / rel)
            conteudo = self._arquivos_projeto.get(abs_path)
            if not conteudo:
                for ap, ct in self._arquivos_projeto.items():
                    if pathlib.Path(ap).name == pathlib.Path(rel).name:
                        conteudo = ct
                        break
            if not conteudo:
                conteudo = conteudo_arquivo(abs_path)
            partes.append(f"[Conteúdo de {rel}]\n```\n{conteudo}\n```")
            nomes.append(rel)
            self._chat.adicionar_contexto_externo(rel)
        if partes:
            self.historico_chat.append({
                "role": "user",
                "content": "Arquivos pedidos:\n\n" + "\n\n".join(partes)
                           + "\n\nAgora responda à pergunta original."
            })
            self._chat.append_mensagem("sistema", f"📂 {', '.join(nomes)}")
            return True

        return False
