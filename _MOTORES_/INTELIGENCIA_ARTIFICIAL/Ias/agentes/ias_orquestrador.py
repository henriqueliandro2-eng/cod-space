# 📁 _PAINEL_DIREITO_/Ias/agentes/ias_orquestrador.py
"""
_OrquestradorMixin — pipeline P→R→C→H, GrafoWorker e controle de threads.

Extraído de painel_ia.py para reduzir o tamanho do arquivo principal.
PainelIA herda este mixin e ganha todos os métodos abaixo via self.

Também contém _FaissIndexWorker (QObject privado, usado por _iniciar_faiss_index).

Pipeline linear (quando GrafoWorker indisponível):
  _iniciar_planer   → PlanejadorWorker (opcional, pergunta ≥ 120 chars)
  _iniciar_ia_direto → IAWorker (sempre)
  _iniciar_critico  → CriticoWorker (opcional)
  _iniciar_hen     → HenWorker (opcional)

Pipeline grafo (quando langgraph disponível):
  _iniciar_grafo    → GrafoWorker (Planejador/Crítico/Hen internos ao grafo)

Controle:
  _parar_ia         → cancela geração ativa + QProcesses abertos
  encerrar_threads  → bloqueia brevemente para fechar tudo ao fechar a IDE
"""
import pathlib
import re
from functools import wraps

from PySide6.QtCore import Qt, QThread, QObject, Signal, Slot, QSize
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from .ias_works import IAWorker
from .._regexes import (
    _eh_pergunta_simples,
    _RE_FERR_LER,
    _RE_FERR_LISTAR,
    _RE_FERR_CRIAR,
    _RE_FERR_DELETAR,
    _RE_FERR_EDITAR,
    _RE_PLACEHOLDER,
    _RE_CIRURGICO,
    _RE_HEN_RUN,
    _RE_HEN_PWSH,
    _RE_HEN_DEL,
    _RE_HEN_GIT,
    _RE_HEN_PIP,
    _RE_HEN_EXEC,
    _RE_VER,
    _RE_PIP_MENTION,
)


def _slot_seguro(nome: str, *, grafo: bool = False):
    """Impede que exceções de callbacks Qt vazem para sys.excepthook."""
    def decorador(func):
        @wraps(func)
        def protegido(self, *args, **kwargs):
            try:
                return func(self, *args, **kwargs)
            except Exception as exc:
                log.erro("ias_orquestrador.py", nome, str(exc))
                try:
                    self._chat.append_mensagem(
                        "sistema",
                        f"Falha isolada na execução da IA: {exc}",
                    )
                except Exception:
                    pass
                try:
                    if grafo:
                        self._finalizar_resposta_grafo()
                    else:
                        self._finalizar_ia()
                except Exception as final_exc:
                    log.erro(
                        "ias_orquestrador.py",
                        f"{nome}.finalizar",
                        str(final_exc),
                    )
        return protegido
    return decorador


# ── IMP-06: worker de indexação FAISS ────────────────────────────────────────
class _FaissIndexWorker(QObject):
    """Indexa arquivos .py do projeto no FAISS em background (IMP-06).
    Falha silenciosa se faiss-cpu ou sentence-transformers não instalados."""

    finalizado = Signal()

    def __init__(self, raiz: pathlib.Path, caminhos: list):
        super().__init__()
        self._raiz     = raiz
        self._caminhos = caminhos

    @Slot()
    def rodar(self):
        diagnostico_workers.run_enter(self)
        try:
            from ..memoria.vetores.indice import IndiceVetorial
            indice = IndiceVetorial(self._raiz)
            if not indice.carregar_ou_criar():
                return  # faiss ou sentence-transformers ausente

            # ── Incremental: skip se nenhum .py mudou desde a última indexação ──
            if indice.esta_atualizado(self._caminhos):
                log.ok("ias_orquestrador.py", "_FaissIndexWorker.rodar",
                       "Índice FAISS já atualizado — nenhum arquivo .py modificado")
                return

            # Algum arquivo mudou → reconstrução completa do zero
            indice.limpar()
            log.info("ias_orquestrador.py", "_FaissIndexWorker.rodar",
                     "Reconstruindo índice FAISS (arquivos modificados detectados)")

            textos: list = []
            fontes:  list = []
            for caminho in self._caminhos:
                if not str(caminho).endswith(".py"):
                    continue
                try:
                    conteudo = pathlib.Path(caminho).read_text(
                        encoding="utf-8", errors="ignore"
                    )
                    rel = str(pathlib.Path(caminho).relative_to(self._raiz))
                    for i in range(0, max(1, len(conteudo) - 511), 256):
                        chunk = conteudo[i:i + 512].strip()
                        if len(chunk) >= 20:
                            textos.append(chunk)
                            fontes.append(rel)
                except Exception:
                    continue
            if textos:
                indice.adicionar_textos(textos, fontes)
                indice.salvar()
            diagnostico_workers.result(self, result_kind="faiss_index", files=len(textos))
        except Exception as exc:
            diagnostico_workers.error(self, exc)
            log.info("ias_orquestrador.py", "_FaissIndexWorker.rodar",
                     f"FAISS indisponível: {exc}")
        finally:
            diagnostico_workers.run_exit(self)
            self.finalizado.emit()


class _GrafoUiRelay(QObject):
    """Entrega eventos do GrafoWorker em um QObject da thread da interface.

    O GrafoWorker pode emitir sinais a partir de callbacks de provedores que
    usam threads Python próprias.  Conectar esses sinais diretamente a métodos
    herdados pelo PainelIA deixava a afinidade do receptor dependente do
    binding Python.  Este relay é criado com PainelIA como parent e expõe
    slots Qt reais para tornar a fronteira GUI explícita.
    """

    def __init__(self, painel):
        super().__init__(painel)
        self._painel = painel

    @Slot(str)
    def chunk(self, delta: str) -> None:
        self._painel._on_grafo_chunk_ui(delta)

    @Slot(str)
    def resposta(self, texto: str) -> None:
        self._painel._on_fim_grafo(texto)

    @Slot(str)
    def hen(self, analise: str) -> None:
        self._painel._on_grafo_hen_ui(analise)

    @Slot(str, str)
    def planejador(self, nome: str, texto: str) -> None:
        self._painel._on_planejador_pill(nome, texto)

    @Slot(str, str)
    def critico(self, nome: str, texto: str) -> None:
        self._painel._on_critico_pill(nome, texto)

    @Slot(str)
    def erro(self, texto: str) -> None:
        self._painel._on_erro(texto)

    @Slot(str, str)
    def status(self, icone: str, texto: str) -> None:
        self._painel._on_status_grafo(icone, texto)


class _HenUiRelay(QObject):
    """Entrega o resultado do Hen exclusivamente na thread da interface."""

    def __init__(self, painel):
        super().__init__(painel)
        self._painel = painel

    @Slot(str)
    def pronto(self, analise: str) -> None:
        self._painel._on_hen_pronto(analise)

    @Slot(str)
    def erro(self, texto: str) -> None:
        self._painel._on_hen_erro(texto)


class _GrafoThreadFinishedRelay(QObject):
    """Converte QThread.finished em uma chamada de finalização na GUI."""

    def __init__(self, painel, thread, worker):
        super().__init__(painel)
        self._painel = painel
        self._thread = thread
        self._worker = worker

    @Slot()
    def entregar(self) -> None:
        self._painel._on_grafo_thread_finished(self._thread, self._worker)
        relays = getattr(self._painel, "_grafo_finish_relays", None)
        if relays is not None:
            relays.discard(self)


# ── Orquestrador ──────────────────────────────────────────────────────────────
class _OrquestradorMixin:
    """Mixin puro (sem QObject). Requer self com atributos de PainelIA."""

    # ── Planejador ────────────────────────────────────────────────────────────
    def _diagnosticar_par(self, component: str, thread, worker,
                          pipeline_stage: str | None = None,
                          source: str = "orchestrator"):
        """Associa um worker e sua QThread sem alterar o ciclo de vida."""
        stage = pipeline_stage or component
        turn_id = getattr(self, "_diag_turn_id", None)
        task = diagnostico_workers.nova_task(
            component, turn_id=turn_id, pipeline_stage=stage,
            project_root=getattr(self, "_raiz", None),
        )
        diagnostico_workers.bind(
            task, worker, thread, component=component,
            pipeline_stage=stage, turn_id=turn_id,
            project_root=getattr(self, "_raiz", None),
        )
        try:
            thread._hen_diag_worker = worker
            thread._hen_diag_component = component
            thread._hen_diag_turn_id = turn_id
        except Exception:
            pass
        # O worker pertence à thread. A destruição deve ser solicitada pelo
        # sinal finished da thread, nunca por um callback que ainda possa
        # estar executando no OS thread do worker.
        try:
            thread.finished.connect(worker.deleteLater)
        except Exception:
            pass
        diagnostico_workers.start_requested(
            task, component, turn_id, source=source,
        )
        thread.finished.connect(
            lambda t=task, c=component, turn=turn_id:
                diagnostico_workers.finished(t, c, turn, source="qt")
        )
        try:
            worker.destroyed.connect(
                lambda _obj=None, t=task, c=component, turn=turn_id:
                    diagnostico_workers.destroyed(t, c, turn, object_kind="worker")
            )
        except Exception:
            pass
        try:
            thread.destroyed.connect(
                lambda _obj=None, t=task, c=component, turn=turn_id:
                    diagnostico_workers.destroyed(t, c, turn, object_kind="thread")
            )
        except Exception:
            pass
        return task


    def _iniciar_planer(self):
        """Dispara PlanejadorWorker antes da IA principal responder."""
        from ..ias_Config import provedor_para_papel as _ppp
        from .ias_planejador import PlanejadorWorker
        lista_pl = _ppp("planejador") or _ppp("principal")
        cfg_pl   = lista_pl[0] if lista_pl else self.config
        self._set_status("mdi.head-cog", "Planejando...", "P")
        self.ia_respondendo = True
        self._chat.set_digitando(True)
        if self._planer_thread is not None:
            self._encerrar_par(self._planer_thread, self._planer_worker)
            self._planer_thread = None
        if self._planer_worker is not None:
            self._planer_worker = None
        _t = QThread()
        _w = PlanejadorWorker(self._ultima_msg_usuario, self.historico_chat, cfg_pl)
        self._planer_thread = _t
        self._planer_worker = _w
        _w.moveToThread(_t)
        self._diagnosticar_par("PLANNER", _t, _w, "PLANNER")
        _t.started.connect(_w.rodar)
        _w.plano_pronto.connect(self._on_planer_pronto, Qt.ConnectionType.QueuedConnection)
        _w.erro.connect(self._on_planer_erro, Qt.ConnectionType.QueuedConnection)
        _t.finished.connect(lambda t=_t, w=_w: self._liberar_thread(t, w))
        _t.start()

    @Slot(str)
    def _on_planer_erro(self, e: str):
        """Slot seguro — roda no GUI thread via QueuedConnection."""
        log.info("ias_orquestrador.py", "_on_planer_erro", f"Planer falhou: {e}")
        self._encerrar_par(self._planer_thread, self._planer_worker)
        self._planer_thread = None
        self._planer_worker = None
        self._set_status("mdi.robot", "Respondendo...", "R")
        self._iniciar_ia_direto()

    def _on_planer_pronto(self, plano: str):
        """Injeta o plano como contexto oculto e dispara a IA principal."""
        log.ok("ias_orquestrador.py", "_on_planer_pronto", f"Plano recebido ({len(plano)} chars)")
        self._plano_pendente = (
            f"[PLANO DE RACIOCÍNIO — gerado automaticamente, não mencione ao usuário]\n{plano}"
        )
        self._encerrar_par(self._planer_thread, self._planer_worker)
        self._planer_thread = None
        self._planer_worker = None
        self._set_status("mdi.check-circle", "Plano pronto", "C")
        self.ia_respondendo = False
        self._chat.set_digitando(False)
        self._iniciar_ia_direto()

    # ── IA principal ──────────────────────────────────────────────────────────

    def _iniciar_ia(self):
        """Ponto de entrada principal — usa GrafoWorker se disponível (IMP-05)."""
        if getattr(self, "_barreira_ferramentas_ativa", False):
            return
        from ..ias_Config import provedor_para_papel as _ppp
        self._em_revisao = False
        self._pergunta_eh_simples = _eh_pergunta_simples(self._ultima_msg_usuario)
        # IMP-05: GrafoWorker tem prioridade; planejador/crítico internos ao grafo
        if self._grafo is not None or getattr(self, "_grafo_lazy", False):
            self._iniciar_grafo()
        elif bool(_ppp("planejador")) and self._ultima_msg_usuario and not self._pergunta_eh_simples:
            self._iniciar_planer()
        else:
            self._iniciar_ia_direto()

    def _iniciar_loop_agente(self) -> None:
        """Inicia o loop Agir → Ferramenta → Resultado para uma tarefa."""
        self._agente_loop_ativo = True
        self._agente_passos = 0
        self._agente_acoes = []
        self._ferramentas_turno = 0
        self._set_status("mdi.robot-outline", "Analisando projeto...", "R")
        self._chat.set_status_agente("Analisando projeto...")

    def _finalizar_loop_agente(self, motivo: str = "") -> None:
        """Mostra um resumo final visível e encerra o loop autônomo."""
        if not getattr(self, "_agente_loop_ativo", False):
            return
        self._agente_loop_ativo = False
        self._barreira_ferramentas_ativa = False
        self._ferramentas_pendentes = 0
        self._resultados_ferramentas = []
        linhas = ["Resumo da execução da IA:"]
        for acao in getattr(self, "_agente_acoes", []):
            ok = bool(acao.get("ok"))
            ferramenta = str(acao.get("tool") or "FERRAMENTA")
            alvo = str(
                acao.get("path")
                or acao.get("comando")
                or acao.get("alvo")
                or "concluído"
            )
            detalhe = str(
                acao.get("summary")
                or acao.get("error")
                or acao.get("erro")
                or "Concluído"
            )
            linhas.append(
                f"{'✅' if ok else '❌'} {ferramenta}: {alvo} — {detalhe}"
            )
        if len(linhas) == 1:
            linhas.append("Nenhuma ferramenta foi necessária.")
        if motivo:
            linhas.append(f"Motivo: {motivo}")
        self._chat.append_mensagem("assistant", "\n".join(linhas), "IA")
        self._set_status(None, "")
        self._chat.set_status_agente("Tarefa concluída")
        self._chat.set_digitando(False)
        self.ia_respondendo = False

    def _solicitar_continuacao_agente(
        self,
        motivo: str,
        *,
        grafo: bool,
    ) -> None:
        """Reenvia feedback real ao agente sem encerrar a tarefa."""
        if not getattr(self, "_agente_loop_ativo", False):
            return
        if getattr(self, "_agente_passos", 0) >= 8:
            if grafo:
                self._finalizar_resposta_grafo()
            else:
                self._finalizar_ia()
            self._finalizar_loop_agente(
                "Limite de 8 passos autônomos atingido."
            )
            return
        self.historico_chat.append({
            "role": "user",
            "content": (
                "[CONTINUAÇÃO AUTOMÁTICA]\n"
                f"{motivo}\n"
                "Use o bloco de ferramenta HEN-* correspondente nesta rodada. "
                "Não responda apenas com texto. Continue até concluir o pedido."
            ),
        })
        self._set_status(
            "mdi.robot-outline",
            "Continuando tarefa...",
            "R",
        )
        self._chat.set_status_agente("Continuando tarefa...")
        if grafo:
            self._grafo_reinicio_pendente = True
            self._finalizar_resposta_grafo()
        else:
            self._finalizar_ia()
            self._iniciar_ia()

    def _resposta_tem_ferramenta(self, resposta: str) -> bool:
        """Detecta protocolos que exigem conclusão antes da resposta final."""
        regexes = (
            _RE_FERR_CRIAR,
            _RE_FERR_DELETAR,
            _RE_FERR_LER,
            _RE_FERR_LISTAR,
            _RE_FERR_EDITAR,
            _RE_CIRURGICO,
            _RE_HEN_RUN,
            _RE_HEN_PWSH,
            _RE_HEN_DEL,
            _RE_HEN_GIT,
            _RE_HEN_PIP,
            _RE_HEN_EXEC,
            _RE_VER,
        )
        return any(regex.search(resposta) for regex in regexes)

    def _pedido_acao_sem_ferramenta(self, resposta: str) -> bool:
        """Detecta pedido operacional sem bloco real de ferramenta."""
        pedido = getattr(self, "_ultima_msg_usuario", "") or ""
        pediu_gravacao = bool(
            re.search(
                r"\b(?:criar|cria|crie|gerar|gera|gere|montar|monta|"
                r"editar|edite|alterar|altere|modificar|modifique|"
                r"corrigir|corrija|reescrever|reescreva|refatorar|refatore|"
                r"arrumar|arrume|fazer|faça|apagar|apaga|apague|deletar|"
                r"delete|remover|remove|remova|executar|execute|rodar|roda|"
                r"rode|testar|testa|teste|instalar|instala|instale|commit|"
                r"commitar|commita|commite|revisar|revisa|revise|analisar|"
                r"analisa|analise|examinar|examina|verificar|verifica|"
                r"verifique|listar|lista|liste|ler|lê|leia)\b",
                pedido,
                re.IGNORECASE,
            )
        )
        return pediu_gravacao and not self._resposta_tem_ferramenta(resposta)

    def _iniciar_barreira_ferramentas(self, resposta: str) -> None:
        self._barreira_ferramentas_ativa = self._resposta_tem_ferramenta(resposta)
        self._ferramentas_pendentes = 0
        self._resultados_ferramentas = []
        self._resposta_pendente_ferramentas = (
            resposta if self._barreira_ferramentas_ativa else None
        )

    def _ferramenta_async_iniciada(self) -> bool:
        limite = 8
        self._ferramentas_turno = getattr(self, "_ferramentas_turno", 0) + 1
        if self._ferramentas_turno > limite:
            self._barreira_ferramentas_ativa = False
            self._ferramentas_pendentes = 0
            self._set_status(None, "")
            self._chat.append_mensagem(
                "sistema",
                f"Limite de segurança atingido ({limite} ferramentas neste turno).",
            )
            return False
        self._ferramentas_pendentes += 1
        self._set_status(
            "mdi-clock-outline",
            "Aguardando resultado da ferramenta...",
            "E",
        )
        return True

    def _resultado_ferramenta_async(self, resultado: str) -> None:
        self._resultados_ferramentas.append(resultado)
        self._ferramentas_pendentes = max(0, self._ferramentas_pendentes - 1)
        if self._ferramentas_pendentes == 0:
            self._finalizar_barreira_ferramentas()

    def _registrar_resultado_ferramenta(self, resultado: dict) -> None:
        """Registra uma ferramenta síncrona sem liberar a barreira cedo."""
        tool = resultado.get("tool", "FERRAMENTA")
        path = resultado.get("path", "")
        body = (
            resultado.get("conteudo")
            or resultado.get("listagem")
            or resultado.get("detail")
            or ""
        )
        if resultado.get("ok"):
            texto = resultado.get("summary", "Operação concluída")
            if body:
                texto += f"\n{body}"
        else:
            texto = f"{resultado.get('summary', 'Falha na operação')}: {resultado.get('error', resultado.get('erro', ''))}"
        self._resultados_ferramentas.append(
            f"[RESULTADO {tool}: {path}]\n{texto}"
        )

    def _finalizar_barreira_ferramentas(self) -> None:
        if not getattr(self, "_barreira_ferramentas_ativa", False):
            return
        if self._ferramentas_pendentes:
            return
        if not self._resultados_ferramentas:
            log.aviso(
                "ias_orquestrador.py",
                "_finalizar_barreira_ferramentas",
                "Barreira encerrada sem resultado real de ferramenta.",
            )
            self._chat.append_mensagem(
                "sistema",
                "⚠️ Nenhuma ferramenta real foi extraída e executada neste turno. "
                "Nenhum arquivo foi gravado.",
            )
            self._barreira_ferramentas_ativa = False
            self._resposta_pendente_ferramentas = None
            self._resultados_ferramentas = []
            self._finalizar_loop_agente(
                "Nenhuma ferramenta real foi extraída e executada."
            )
            return
        self.historico_chat.append({
            # Resultado de ferramenta não é uma nova intenção do usuário.
            # Mantemos um papel não-usuário para impedir reinterpretação do
            # pedido original como uma nova ordem de execução.
            "role": "assistant",
            "content": "\n\n".join(self._resultados_ferramentas),
        })
        self._barreira_ferramentas_ativa = False
        self._resposta_pendente_ferramentas = None
        self._resultados_ferramentas = []
        if (
            getattr(self, "_agente_loop_ativo", False)
            and getattr(self, "_agente_passos", 0) >= 8
        ):
            self._finalizar_loop_agente(
                "Limite de 8 passos autônomos atingido."
            )
            return
        if (
            getattr(self, "_grafo_worker", None) is not None
            and getattr(self, "_thread", None) is not None
        ):
            self._grafo_reinicio_pendente = True
            self._finalizar_resposta_grafo()
            return
        self._finalizar_ia()
        self._iniciar_ia()

    def _iniciar_ia_direto(self):
        """Chama a IA principal diretamente (sem Planer)."""
        self._run_cancelado = False   # reset do flag de stop antes de cada geração nova
        self._raiz_no_inicio_ia = self._raiz   # IMP-17: fotografia da raiz ativa
        self._set_status("mdi.robot", "Respondendo...", "R")
        from ..ias_Config import provedor_para_papel as _ppp
        lista = _ppp("principal")
        self._fallback_ia: list = list(lista[1:]) if lista else []
        cfg_ia = lista[0] if lista else self.config
        nome_ia = cfg_ia.get("nome", "IA")  # nome do provedor para exibir no cabeçalho
        self._lbl_provedor.setText(nome_ia)  # atualiza label no topo do painel
        self.ia_respondendo = True
        self._chat.set_digitando(True)
        self._chat.append_mensagem("assistant", "", nome_ia)
        # Janela deslizante: system prompt + últimas 40 msgs — evita estourar context window
        _sys  = [m for m in self.historico_chat if m["role"] == "system"]
        _msgs = [m for m in self.historico_chat if m["role"] != "system"]
        _extra_sys = []
        if getattr(self, "_plano_pendente", None):
            _extra_sys = [{"role": "system", "content": self._plano_pendente}]
            self._plano_pendente = None
        _t = QThread()
        _w = IAWorker(_sys + _extra_sys + _msgs[-40:], cfg_ia)
        self._thread = _t
        self._worker = _w
        _w.moveToThread(_t)
        self._diagnosticar_par("IA_MAIN", _t, _w, "IA_MAIN")
        _t.started.connect(_w.rodar)
        _w.resposta_chunk.connect(self._chat.append_chunk, Qt.ConnectionType.QueuedConnection)
        _w.resposta_fim.connect(self._on_fim, Qt.ConnectionType.QueuedConnection)
        _w.erro.connect(self._on_erro, Qt.ConnectionType.QueuedConnection)
        # Garante limpeza mesmo se _finalizar_ia não for chamado
        _t.finished.connect(lambda t=_t, w=_w: self._liberar_thread(t, w))
        _t.start()

    # ⚠️  função grande (64 linhas)
    @Slot(str)
    @_slot_seguro("_on_fim")
    def _on_fim(self, resposta: str):
        # IMP-17: descarta resposta se o projeto foi trocado durante a geração
        _raiz_req = getattr(self, "_raiz_no_inicio_ia", None)
        if _raiz_req is not None and _raiz_req != self._raiz:
            log.info("ias_orquestrador.py", "_on_fim",
                     "Resposta descartada — projeto trocado durante geração")
            self._chat.append_mensagem(
                "sistema",
                "⚠️ Resposta descartada — o projeto foi trocado durante a geração."
            )
            self._finalizar_ia()
            return
        if getattr(self, "_agente_loop_ativo", False):
            self._agente_passos += 1
            if self._agente_passos > 8:
                self._finalizar_loop_agente(
                    "Limite de 8 passos autônomos atingido."
                )
                return
        # Compatibilidade com chamadas textuais legadas (read_file/list_files).
        # Elas precisam ser executadas antes de salvar a resposta do modelo,
        # para que a chamada crua não fique no histórico como se fosse resposta.
        if self._processar_chamadas_legadas(resposta):
            self._finalizar_ia()
            return

        self._iniciar_barreira_ferramentas(resposta)
        if not self._barreira_ferramentas_ativa:
            self.historico_chat.append({"role": "assistant", "content": resposta})
            if self._pedido_acao_sem_ferramenta(resposta):
                self._solicitar_continuacao_agente(
                    "A resposta anterior não continha um bloco válido de "
                    "HEN-* para a ação solicitada. Nenhuma ferramenta foi executada.",
                    grafo=False,
                )
                return
        if not _RE_FERR_LER.search(resposta) and not _RE_FERR_LISTAR.search(resposta):
            self._ler_consecutivo = 0

        # 1. IA pediu arquivos com [VER:] → injeta e re-chama (IMP-07: MAX_ITERS=5)
        if self._resolver_ver_resposta(resposta):
            self._ia_iter += 1
            if self._ia_iter >= 5:
                self._chat.append_mensagem(
                    "sistema",
                    f"⚠️ Loop de leitura encerrado — a IA já pediu "
                    f"{self._ia_iter} arquivos nesta resposta (limite: 5). "
                    "Reformule a pergunta ou injete o contexto manualmente."
                )
                self._ia_iter = 0
                self._finalizar_ia()
                return
            self._set_status("mdi.file-search", f"Lendo arquivo... ({self._ia_iter}/5)", "L")
            self._finalizar_ia()
            if self._barreira_ferramentas_ativa:
                self._finalizar_barreira_ferramentas()
            else:
                self._iniciar_ia()
            return

        # 2. Detecta placeholders — bloqueia salvamento
        ph = _RE_PLACEHOLDER.search(resposta)
        if ph:
            self._chat.append_mensagem(
                "sistema",
                f"⚠️ Código incompleto detectado: \"{ph.group(0).strip()[:60]}\"\n"
                "Nenhum arquivo salvo. Peça para a IA completar."
            )
            self._salvar_historico_disco()
            self._finalizar_loop_agente(
                "Código incompleto detectado; nenhum arquivo foi salvo."
            )
            self._finalizar_ia()
            return

        # 2.5. Ferramentas: fila dedicada fora da MainThread.
        self._executar_ferramentas(resposta)

        if self._barreira_ferramentas_ativa:
            if self._ferramentas_pendentes:
                self._finalizar_ia()
                return
            self._finalizar_barreira_ferramentas()
            return

        # 2.7. Botão pip rápido para menções em texto livre (sem HEn-PIP)
        _hen_pip_pkgs = {p.strip().lower() for p in _RE_HEN_PIP.findall(resposta)}
        for _pkg in _RE_PIP_MENTION.findall(resposta):
            if _pkg.strip().lower() not in _hen_pip_pkgs:
                self._chat.add_pip_btn(_pkg.strip())

        # 4. Atualiza memória hen
        self._hen.processar_resposta(resposta)
        n_mem = self._hen.n_entradas_memoria()
        self._lbl_mem.setText(f"  {n_mem}")

        self._salvar_historico_disco()
        self._ultima_resposta_ia = resposta
        # A resposta principal ainda pode passar por Crítico/hen?. Mantém
        # o turno ocupado até esses agentes auxiliares terminarem.
        self._finalizar_ia(manter_pipeline=True)
        self._atualizar_tokens()

        # ── Pipeline pós-resposta — baseado em configuração ──────────────────
        from ..ias_Config import provedor_para_papel as _ppp
        # N-01: pula Crítico para perguntas simples (< 120 chars sem código)
        if (bool(_ppp("critico")) and self._ultima_msg_usuario
                and not self._em_revisao and not self._pergunta_eh_simples):
            self._iniciar_critico(self._ultima_msg_usuario, resposta)
            return

        self._finalizar_hen_pendente(resposta)

    def _on_erro(self, msg: str):
        if getattr(self, "_fallback_ia", []):
            cfg = self._fallback_ia.pop(0)
            nome = cfg.get("nome", "IA alternativa")
            self._chat.append_mensagem("sistema", f"⚠ Falha — tentando {nome}...")
            self._finalizar_ia()
            self._iniciar_ia_com_fallback(cfg)
            return

        # BUG-ERR-01: detecta erros de dependência faltando e mostra instrução clara
        _msg_final = msg
        _deps_faltando = {
            "pydantic_core": (
                "pydantic-core openai"
            ),
            "langchain_core": (
                "langchain-core langchain-openai"
            ),
            "langgraph": (
                "langgraph"
            ),
        }
        for _mod, _pkg in _deps_faltando.items():
            if _mod in msg:
                _msg_final = (
                    f"❌ Dependência faltando: <code>{_mod}</code> não encontrado.<br>"
                    f"Execute no terminal do hen IDE (não o terminal do projeto):<br>"
                    f"<code>pip install --upgrade {_pkg}</code><br>"
                    f"Detalhe técnico: {msg}"
                )
                break
        else:
            _msg_final = f"❌ {msg}"
        self._chat.append_mensagem("sistema", _msg_final)
        self._finalizar_ia()

    # ── IMP-05: GrafoWorker (LangGraph) ──────────────────────────────────────

    def _tentar_compilar_grafo(self, raiz: pathlib.Path):
        """Tenta compilar o grafo LangGraph. Falha silenciosa se langgraph ausente."""
        try:
            from ..memoria.grafo import criar_grafo
            ckpt = None
            try:
                import sqlite3 as _sqlite3
                from langgraph.checkpoint.sqlite import SqliteSaver
                db_path = raiz / ".hen" / "ia" / "estado.db"
                db_path.parent.mkdir(parents=True, exist_ok=True)
                _conn = _sqlite3.connect(str(db_path), check_same_thread=False)
                ckpt = SqliteSaver(_conn)
            except Exception:
                pass  # checkpointer indisponível — grafo funciona sem ele
            self._grafo = criar_grafo(ckpt)
            if self._grafo:
                log.ok("ias_orquestrador.py", "_tentar_compilar_grafo", "GrafoWorker disponível")
            else:
                log.info("ias_orquestrador.py", "_tentar_compilar_grafo",
                         "LangGraph ausente → pipeline legado ativo")
        except Exception as exc:
            log.info("ias_orquestrador.py", "_tentar_compilar_grafo", f"Grafo falhou: {exc}")
            self._grafo = None

    def _iniciar_grafo(self):
        """Usa GrafoWorker quando langgraph está disponível (IMP-05)."""
        if self.ia_respondendo and (
            self._thread is not None or self._grafo_worker is not None
        ):
            log.info(
                "ias_orquestrador.py",
                "_iniciar_grafo",
                "Inicialização duplicada ignorada; já há uma execução ativa.",
            )
            return

        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 01 — entrada",
        )
        # ── R6-01 (rev2): guard — para thread/worker anteriores antes de substituir ──
        # Problema original: HEn-LER/_iniciar_ia() chamado de dentro de
        # _on_fim_grafo() enquanto hen_no ainda rodava no OS thread.
        # _iniciar_grafo() sobrescrevia self._thread → GC destruía wrapper
        # → "QThread: Destroyed while thread is still running" (exit 1).
        #
        # Solução:
        #  1. Desconectar finished do thread antigo — evita _on_grafo_thread_finished
        #     espúrio (R6-04 também cobre isso, mas belt-and-suspenders).
        #  2. Desconectar sinais do worker — chunks/respostas orfãos não chegam
        #     ao contexto do novo GrafoWorker.
        #  3. quit() + deleteLater() NÃO BLOQUEANTE: Qt mantém referência C++
        #     internamente até o OS thread terminar; Python não destrói o wrapper.
        #     Sem wait() → UI livre imediatamente.
        if self._thread is not None:
            self._encerrar_par(self._thread, self._grafo_worker or self._worker)
            self._thread = None
        if self._grafo_worker is not None:
            for _sig in ("chunk_emitido", "resposta_completa", "hen_pronto",
                         "planejador_pronto", "critico_pronto", "erro",
                         "finalizado", "status_atualizado"):
                try:
                    getattr(self._grafo_worker, _sig).disconnect()
                except Exception:
                    pass
            self._grafo_worker = None
        # ── fim guard R6-01 ───────────────────────────────────────────────────

        from ..memoria.grafo import GrafoWorker
        from ..ias_Config import provedor_para_papel as _ppp
        try:
            from langchain_core.messages import HumanMessage, AIMessage
            from ..memoria.estado import EstadoHen
        except ImportError:
            log.info("ias_orquestrador.py", "_iniciar_grafo",
                     "langchain_core ausente → fallback pipeline legado")
            self._grafo = None
            self._iniciar_ia_direto()
            return

        self._raiz_no_inicio_ia = self._raiz
        self._usando_grafo = True
        self._set_status("mdi.robot", "Respondendo...", "R")

        msgs_lc = []
        for m in self.historico_chat:
            role = m.get("role", "")
            cont = m.get("content", "")
            if role == "system":
                from langchain_core.messages import SystemMessage
                msgs_lc.append(SystemMessage(content=cont))
            elif role == "user":
                msgs_lc.append(HumanMessage(content=cont))
            elif role == "assistant":
                msgs_lc.append(AIMessage(content=cont))

        cfg_lista = _ppp("principal")
        nome_ia = cfg_lista[0].get("nome", "GrafoWorker") if cfg_lista else "GrafoWorker"
        self._lbl_provedor.setText(nome_ia)

        state = {
            "messages":           msgs_lc,
            "resumo":             "",
            "contexto_projeto":   "",
            "contexto_semantico": "",
            "tokens_estimados":   0,
            "topico_atual":       "",
            "fase":               "respondendo",
            "usar_planejador":    bool(_ppp("planejador")) and not self._pergunta_eh_simples,
            "usar_critico":       bool(_ppp("critico")) and not self._pergunta_eh_simples,
            "raiz_projeto":       str(self._raiz) if self._raiz else "",
        }

        self.ia_respondendo = True
        self._chat.set_digitando(True)
        self._chat.append_mensagem("assistant", "", nome_ia)
        self._chat.set_status_agente("Recuperando contexto do projeto...")

        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 02 — antes de criar QThread",
        )
        _t = QThread()
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 03 — depois de criar QThread; antes de criar GrafoWorker",
        )
        # Se _grafo_lazy estiver ativo, o GrafoWorker compila o grafo e cria
        # o checkpointer dentro da própria thread de execução. Nunca criar a
        # conexão SQLite na GUI e depois compartilhá-la com outro thread.
        _w = GrafoWorker(
            state,
            self._raiz,
            self._grafo,
            compilar_se_necessario=getattr(self, "_grafo_lazy", False),
        )
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 04 — depois de criar GrafoWorker",
        )
        self._thread = _t
        self._worker = None
        self._grafo_worker = _w
        self._diagnosticar_par("GRAPH", _t, _w, "GRAPH")
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 05 — antes de moveToThread",
        )
        _w.moveToThread(_t)
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 06 — depois de moveToThread; antes de thread.started.connect",
        )
        _t.started.connect(_w.rodar)
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 07 — depois de thread.started.connect",
        )
        # Os sinais do grafo podem ser emitidos por callbacks internos do
        # provedor (Dummy-*), não necessariamente pela QThread do worker.
        # O relay é um QObject criado na GUI e possui slots Qt reais; assim,
        # nenhum sinal do worker entrega diretamente em métodos que tocam
        # QWidget/QTextDocument/QTimer.
        _ui = self._grafo_ui_relay
        _w.chunk_emitido.connect(
            _ui.chunk, Qt.ConnectionType.QueuedConnection
        )
        _w.resposta_completa.connect(
            _ui.resposta, Qt.ConnectionType.QueuedConnection
        )
        _w.hen_pronto.connect(
            _ui.hen, Qt.ConnectionType.QueuedConnection
        )
        _w.planejador_pronto.connect(
            _ui.planejador, Qt.ConnectionType.QueuedConnection
        )
        _w.critico_pronto.connect(
            _ui.critico, Qt.ConnectionType.QueuedConnection
        )
        _w.erro.connect(
            _ui.erro, Qt.ConnectionType.QueuedConnection
        )
        _w.finalizado.connect(_t.quit, Qt.ConnectionType.QueuedConnection)
        _w.status_atualizado.connect(
            _ui.status, Qt.ConnectionType.QueuedConnection
        )
        # Não chamar o handler de finalização por uma lambda solta.  Este
        # relay também é um QObject da GUI e retém o par exato thread/worker.
        _finish_relay = _GrafoThreadFinishedRelay(self, _t, _w)
        self._grafo_finish_relays.add(_finish_relay)
        _t.finished.connect(
            _finish_relay.entregar,
            Qt.ConnectionType.QueuedConnection,
        )
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            "fronteira 08 — antes de thread.start",
        )
        _t.start()
        log.info(
            "ias_orquestrador.py",
            "_iniciar_grafo",
            f"fronteira 09 — depois de thread.start; isRunning={_t.isRunning()}",
        )

    @Slot(str, str)
    def _on_planejador_pill(self, nome: str, texto: str) -> None:
        """Exibe pill colapsável com o plano da IA auxiliar (planejador)."""
        if texto.strip():
            self._chat.adicionar_agente(nome, "planejou", texto)

    @Slot(str, str)
    def _on_critico_pill(self, nome: str, texto: str) -> None:
        """Exibe pill colapsável com a revisão da IA auxiliar (crítico)."""
        if texto.strip():
            self._chat.adicionar_agente(nome, "revisou", texto)

    @Slot(str)
    def _on_grafo_chunk_ui(self, delta: str) -> None:
        """Entrega chunks ao chat somente pela thread da interface."""
        self._chat.append_chunk(delta)

    @Slot(str)
    def _on_grafo_hen_ui(self, analise: str) -> None:
        """Entrega a análise hen? somente pela thread da interface."""
        self._chat.adicionar_hen(analise)

    @Slot(str)
    @_slot_seguro("_on_fim_grafo", grafo=True)
    def _on_fim_grafo(self, resposta: str):
        """Handler para resposta_completa do GrafoWorker.
        O crítico pode ser executado internamente pelo grafo, mas hen? é manual.
        NÃO zerar _grafo_worker aqui — o worker continua rodando até finalizar.
        após emitir resposta_completa. Zeramos em _on_grafo_thread_finished."""
        self._usando_grafo = False
        self._ultima_resposta_ia = resposta
        _raiz_req = getattr(self, "_raiz_no_inicio_ia", None)
        if _raiz_req is not None and _raiz_req != self._raiz:
            log.info("ias_orquestrador.py", "_on_fim_grafo",
                     "Resposta descartada — projeto trocado durante geração")
            self._finalizar_resposta_grafo()
            return
        if getattr(self, "_agente_loop_ativo", False):
            self._agente_passos += 1
            if self._agente_passos > 8:
                self._finalizar_loop_agente(
                    "Limite de 8 passos autônomos atingido."
                )
                self._finalizar_resposta_grafo()
                return
        if self._processar_chamadas_legadas(resposta):
            # O GrafoWorker ainda pode estar finalizando nós internos. O
            # reinício será agendado por _on_grafo_thread_finished, depois que
            # a thread atual for liberada.
            self._grafo_reinicio_pendente = True
            self._finalizar_resposta_grafo()
            return

        self._iniciar_barreira_ferramentas(resposta)
        if not self._barreira_ferramentas_ativa:
            self.historico_chat.append({"role": "assistant", "content": resposta})
            if self._pedido_acao_sem_ferramenta(resposta):
                self._solicitar_continuacao_agente(
                    "A resposta anterior não continha um bloco válido de "
                    "HEN-* para a ação solicitada. Nenhuma ferramenta foi executada.",
                    grafo=True,
                )
                return
        if not _RE_FERR_LER.search(resposta) and not _RE_FERR_LISTAR.search(resposta):
            self._ler_consecutivo = 0
        ph = _RE_PLACEHOLDER.search(resposta)
        if ph:
            self._chat.append_mensagem(
                "sistema",
                f"\u26a0\ufe0f Código incompleto: \"{ph.group(0).strip()[:60]}\"\nNenhum arquivo salvo."
            )
            self._salvar_historico_disco()
            self._finalizar_loop_agente(
                "Código incompleto detectado; nenhum arquivo foi salvo."
            )
            self._finalizar_resposta_grafo()
            return
        self._executar_ferramentas(resposta)
        if self._barreira_ferramentas_ativa:
            if self._ferramentas_pendentes:
                self._finalizar_resposta_grafo()
                return
            self._finalizar_barreira_ferramentas()
            return
        _hen_pip_pkgs = {pkg.strip().lower() for pkg in _RE_HEN_PIP.findall(resposta)}
        for _pkg in _RE_PIP_MENTION.findall(resposta):
            if _pkg.strip().lower() not in _hen_pip_pkgs:
                self._chat.add_pip_btn(_pkg.strip())
        self._hen.processar_resposta(resposta)
        self._lbl_mem.setText(f"  {self._hen.n_entradas_memoria()}")
        self._salvar_historico_disco()
        self._finalizar_resposta_grafo()
        self._finalizar_loop_agente()
        self._atualizar_tokens()

    @Slot(str, str)
    def _on_status_grafo(self, icone: str, texto: str):
        """Recebe status_atualizado do GrafoWorker.

        Atualiza barra de status E o label dentro da bolha de streaming.
        """
        _mapa_agente = {
            "Planejando...": "P", "Respondendo...": "R",
            "Revisando...": "C", "Analisando...": "H", "Preparando...": "R",
        }
        _mapa_ui = {
            "Planejando...": "Planejando resposta...",
            "Respondendo...": "Escrevendo resposta...",
            "Revisando...": "Crítico revisando...",
            "Analisando...": "Hen? analisando...",
            "Preparando...": "Preparando...",
        }
        self._set_status(icone, texto, _mapa_agente.get(texto, "R"))
        msg_ui = _mapa_ui.get(texto)
        if msg_ui:
            self._chat.set_status_agente(msg_ui)

    # ── IMP-06: indexação FAISS em background ─────────────────────────────────

    def _iniciar_faiss_index(self, raiz: pathlib.Path, arquivos: dict):
        """Constrói índice FAISS em QThread separada (IMP-06). Falha silenciosa."""
        log.info(
            "ias_orquestrador.py",
            "_iniciar_faiss_index",
            "fronteira 01 — entrada",
        )
        # ── Para a thread anterior se ainda estiver viva (troca de projeto rápida) ──
        # Sem isso: self._faiss_thread é sobrescrito → Python GC destrói o wrapper
        # enquanto o OS thread ainda roda → "QThread: Destroyed while thread still running"
        _old = getattr(self, "_faiss_thread", None)
        if _old is not None:
            try:
                if _old.isRunning():
                    _old.quit()
                    _old.wait(1000)   # FAISS não faz I/O de rede; 1s é suficiente
            except RuntimeError:
                pass   # C++ já destruído pelo deleteLater anterior — ignora
            self._faiss_thread = None
            self._faiss_worker = None

        _t = QThread()
        _w = _FaissIndexWorker(raiz, list(arquivos.keys()))
        self._faiss_thread = _t
        self._faiss_worker = _w
        _w.moveToThread(_t)
        _t.finished.connect(_w.deleteLater)
        self._diagnosticar_par("FAISS", _t, _w, "FAISS")
        _t.started.connect(_w.rodar)
        _w.finalizado.connect(_t.quit)

        # Limpar self._faiss_* após término desta thread específica.
        # Compara identidade (is) para não limpar se uma nova chamada já substituiu.
        def _limpar_faiss(t=_t, w=_w):
            if getattr(self, "_faiss_thread", None) is t:
                self._faiss_thread = None
            if getattr(self, "_faiss_worker", None) is w:
                self._faiss_worker = None
            try:
                t.deleteLater()
            except RuntimeError:
                pass

        _t.finished.connect(_limpar_faiss)
        log.info(
            "ias_orquestrador.py",
            "_iniciar_faiss_index",
            "fronteira 02 — antes de thread.start",
        )
        _t.start()
        log.info(
            "ias_orquestrador.py",
            "_iniciar_faiss_index",
            f"fronteira 03 — depois de thread.start; isRunning={_t.isRunning()}",
        )

    def _iniciar_ia_com_fallback(self, cfg_ia: dict):
        """Reinicia a IA com um provedor de fallback sem re-enviar a mensagem."""
        nome_ia = cfg_ia.get("nome", "IA")  # nome do provedor fallback para o cabeçalho
        self._lbl_provedor.setText(nome_ia)  # atualiza label no topo do painel
        self.ia_respondendo = True
        self._chat.set_digitando(True)
        self._chat.append_mensagem("assistant", "", nome_ia)
        # Janela deslizante — mesmo critério do _iniciar_ia()
        _sys  = [m for m in self.historico_chat if m["role"] == "system"]
        _msgs = [m for m in self.historico_chat if m["role"] != "system"]
        _t = QThread()
        _w = IAWorker(_sys + _msgs[-40:], cfg_ia)
        self._thread = _t
        self._worker = _w
        _w.moveToThread(_t)
        self._diagnosticar_par("IA_MAIN", _t, _w, "IA_MAIN", source="fallback")
        _t.started.connect(_w.rodar)
        _w.resposta_chunk.connect(self._chat.append_chunk, Qt.ConnectionType.QueuedConnection)
        _w.resposta_fim.connect(self._on_fim, Qt.ConnectionType.QueuedConnection)
        _w.erro.connect(self._on_erro, Qt.ConnectionType.QueuedConnection)
        _t.finished.connect(lambda t=_t, w=_w: self._liberar_thread(t, w))
        _t.start()

    # ── Status e finalização ──────────────────────────────────────────────────

    # ⚠️  except genérico vazio
    def _set_status(self, icone, texto: str, agente: str = ""):
        """Atualiza barra de status (icone + texto). icone=None oculta a barra."""
        if not icone:
            self._barra_status.setVisible(False)
            return
        try:
            self._status_ico.setPixmap(icone_tema(icone).pixmap(QSize(12, 12)))
        except Exception as exc:
            log.erro("ias_orquestrador.py", "_set_status", str(exc))
        self._status_txt.setText(texto)
        self._barra_status.setVisible(True)

    def _finalizar_ia(self, manter_pipeline: bool = False):
        if (
            getattr(self, "_barreira_ferramentas_ativa", False)
            and getattr(self, "_ferramentas_pendentes", 0)
        ):
            self._set_status(
                "mdi-clock-outline",
                "Aguardando resultado da ferramenta...",
                "E",
            )
        else:
            self._set_status(None, "")
        if not manter_pipeline:
            self.ia_respondendo = False
            self._chat.set_digitando(False)
        # resposta_fim é entregue por fila enquanto o worker ainda pode estar
        # retornando do método rodar(). Aguarde esse retorno antes de iniciar
        # qualquer etapa seguinte, evitando duas QThreads sobrepostas.
        self._encerrar_par(self._thread, self._worker)
        self._thread = None
        self._worker = None
        # Despacha mensagem pendente do terminal, se houver
        if getattr(self, "_injecao_pendente", None):
            conteudo, origem, arq, cod = self._injecao_pendente
            self._injecao_pendente = None
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, lambda: self.injetar_contexto_terminal(conteudo, origem, arq, cod))
        if not manter_pipeline:
            self._drenar_mensagens_pendentes()

    def _finalizar_resposta_grafo(self):
        """Chamado quando o nó respondedor termina no GrafoWorker.

        Para o spinner mas NÃO mata a thread — o crítico e hen? ainda
        estão rodando. Encerramento completo ocorre em
        _on_grafo_thread_finished, via finalizado→quit→finished.
        """
        self._chat.set_digitando(False)

    def _on_grafo_thread_finished(self, thread, worker):
        """Chamado via _t.finished quando o GrafoWorker termina completamente.

        Equivale ao _finalizar_ia() do pipeline legado — roda só após
        crítico e hen? terem concluído. Não chamar de _on_fim_grafo.
        """
        self._liberar_thread(thread, worker)
        if self._thread is thread:
            self._thread = None
        if self._worker is worker:
            self._worker = None
        if self._grafo_worker is worker:
            self._grafo_worker = None

        # R6-04: só reseta ia_respondendo/spinner se foi o thread ATUAL que
        # terminou. Se um thread anterior foi interrompido pelo guard R6-01
        # (ex.: HEn-LER → _iniciar_ia() chamado de dentro de _on_fim_grafo
        # enquanto hen_no ainda rodava), o novo thread já assumiu self._thread.
        # Resetar ia_respondendo nesse caso zeraria o flag enquanto o novo
        # GrafoWorker ainda está respondendo — permitindo re-entrada.
        #
        # Lógica: se o thread que terminou ERA o atual, o bloco acima já
        # setou self._thread = None. Se self._thread ainda aponta para outro
        # objeto, é porque um novo GrafoWorker foi iniciado — não resetar.
        if self._thread is not None:
            return   # thread antigo/orfão terminou — novo ainda ativo, ignorar

        self._set_status(None, "")
        self.ia_respondendo = False
        self._chat.set_digitando(False)
        self.hen_disponivel.emit(bool(getattr(self, "_ultima_resposta_ia", "").strip()))
        if getattr(self, "_injecao_pendente", None):
            conteudo, origem, arq, cod = self._injecao_pendente
            self._injecao_pendente = None
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, lambda: self.injetar_contexto_terminal(
                conteudo, origem, arq, cod))
        if getattr(self, "_grafo_reinicio_pendente", False):
            self._grafo_reinicio_pendente = False
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self._iniciar_ia)
        else:
            self._drenar_mensagens_pendentes()

    def _encerrar_par(self, thread, worker, timeout_ms: int = 1500) -> None:
        """Espera a saída real de um par antes de perder suas referências."""
        if thread is None:
            return
        try:
            if worker is not None and hasattr(worker, "cancelar"):
                worker.cancelar()
            if thread.isRunning():
                thread.quit()
                if not thread.wait(timeout_ms):
                    thread.terminate()
                    thread.wait(500)
            if not thread.isRunning():
                thread.deleteLater()
        except RuntimeError:
            # Wrapper C++ já destruído pelo Qt; não há recurso vivo para
            # substituir ou aguardar.
            pass

    def _liberar_thread(self, thread, worker):
        """Libera um par somente depois que a thread terminou."""
        if thread is not None:
            try:
                if thread.isRunning():
                    thread.quit()
                else:
                    thread.deleteLater()
            except RuntimeError:
                pass

    def encerrar_threads(self):
        """Chamado pelo MainWindow.closeEvent — para todas as QThreads da IA
        (principal, planejador, crítico, hen) antes do app fechar.

        Diferente de _liberar_thread()/_iniciar_*(), aqui é seguro bloquear
        por um curto período: estamos fechando a IDE, não respondendo a uma
        interação do usuário. Sem isso, uma resposta de IA ainda em voo ao
        fechar a janela gera "QThread: Destroyed while thread is still
        running" (a thread nunca chega a emitir 'finished').
        """
        pares = (
            # _iniciar_grafo usa self._thread para a QThread e self._grafo_worker para o worker
            (self._thread, self._grafo_worker),
            (self._thread, self._worker),
            (getattr(self, "_hen_thread", None), getattr(self, "_hen_worker", None)),
            (getattr(self, "_planer_thread", None), getattr(self, "_planer_worker", None)),
            (getattr(self, "_critico_thread", None), getattr(self, "_critico_worker", None)),
            (getattr(self, "_faiss_thread", None), getattr(self, "_faiss_worker", None)),
            (getattr(self, "_projeto_leitor_thread", None),
             getattr(self, "_projeto_leitor_worker", None)),
            (getattr(self, "_preparacao_thread", None),
             getattr(self, "_preparacao_worker", None)),
            (getattr(self, "_ferramentas_thread", None),
             getattr(self, "_ferramentas_worker", None)),
        )
        for thread, worker in pares:
            if thread is None:
                continue
            try:
                if worker is not None and hasattr(worker, "cancelar"):
                    worker.cancelar()
                if thread.isRunning():
                    self._evento_ciclo_thread(
                        "QUIT_REQUESTED", thread, worker
                    )
                    thread.quit()
                    self._evento_ciclo_thread(
                        "WAIT_BEGIN", thread, worker, timeout_ms=3000
                    )
                    if not thread.wait(3000):  # thread bloqueada em I/O de rede
                        self._evento_ciclo_thread(
                            "WAIT_END", thread, worker, finished=False
                        )
                        self._evento_ciclo_thread(
                            "TERMINATE", thread, worker
                        )
                        thread.terminate()     # forca encerramento
                        self._evento_ciclo_thread(
                            "WAIT_BEGIN", thread, worker,
                            timeout_ms=500, forced=True
                        )
                        thread.wait(500)
                        self._evento_ciclo_thread(
                            "WAIT_END", thread, worker,
                            finished=not thread.isRunning(), forced=True
                        )
                    else:
                        self._evento_ciclo_thread(
                            "WAIT_END", thread, worker, finished=True
                        )
                thread.deleteLater()
            except Exception:
                pass
            if worker is not None:
                try:
                    worker.deleteLater()
                except Exception:
                    pass
        self._thread = None
        self._worker = None
        self._grafo_worker = None
        self._hen_thread = None
        self._hen_worker = None
        self._planer_thread = None
        self._planer_worker = None
        self._critico_thread = None
        self._critico_worker = None
        self._faiss_thread = None
        self._faiss_worker = None
        self._projeto_leitor_thread = None
        self._projeto_leitor_worker = None
        self._preparacao_thread = None
        self._preparacao_worker = None
        self._ferramentas_thread = None
        self._ferramentas_worker = None

        # Leitores antigos podem continuar drenando um os.walk() depois de
        # uma troca rápida de projeto; não deixe o conjunto global perder
        # essas referências durante o encerramento.
        try:
            from ..painel_ia import _threads_leitor_projeto
            for thread in list(_threads_leitor_projeto):
                try:
                    if thread.isRunning():
                        self._evento_ciclo_thread(
                            "QUIT_REQUESTED", thread, None
                        )
                        thread.quit()
                        self._evento_ciclo_thread(
                            "WAIT_BEGIN", thread, None, timeout_ms=1500
                        )
                        if not thread.wait(1500):
                            self._evento_ciclo_thread(
                                "WAIT_END", thread, None, finished=False
                            )
                            self._evento_ciclo_thread(
                                "TERMINATE", thread, None
                            )
                            thread.terminate()
                            self._evento_ciclo_thread(
                                "WAIT_BEGIN", thread, None,
                                timeout_ms=500, forced=True
                            )
                            thread.wait(500)
                            self._evento_ciclo_thread(
                                "WAIT_END", thread, None,
                                finished=not thread.isRunning(), forced=True
                            )
                        else:
                            self._evento_ciclo_thread(
                                "WAIT_END", thread, None, finished=True
                            )
                except RuntimeError:
                    _threads_leitor_projeto.discard(thread)
        except Exception:
            pass

        # FIX-QPROC: Terminar QProcesses de HEN-RUN / HEN-PWSH / HEN-GIT / HEN-PIP.
        # encerrar_threads() so lidava com QThreads; ao fechar a IDE com abas
        # PowerShell/cmd ainda rodando, Qt destruia os objetos QProcess sem
        # terminar o processo filho -> "QProcess: Destroyed while process
        # (powershell.exe) is still running" (3x nos logs de sessao).
        # FIX: desconectar finished + terminate + kill (fallback) em todos.
        from PySide6.QtCore import QProcess as _QProcess
        for _lista_nome in ("_procs_run", "_procs_git", "_procs_pip"):
            for _p in list(getattr(self, _lista_nome, [])):
                try:
                    _p.finished.disconnect()
                except Exception:
                    pass
                try:
                    if _p.state() != _QProcess.ProcessState.NotRunning:
                        _p.terminate()
                        if not _p.waitForFinished(500):
                            _p.kill()
                            _p.waitForFinished(200)
                except Exception:
                    pass
        self._procs_run = []
        self._procs_git = []
        self._procs_pip = []

    # ── Crítico ───────────────────────────────────────────────────────────────

    def _iniciar_critico(self, pergunta: str, resposta_ia: str):
        """Dispara CriticoWorker para revisar a resposta antes de exibir ao usuário."""
        try:
            from .ias_critico import CriticoWorker
        except Exception as e:
            self._chat.append_mensagem("sistema", f"❌ Crítico import erro: {e}")
            self._iniciar_hen_apos_critico(pergunta, resposta_ia)
            return

        from ..ias_Config import provedor_para_papel as _ppp
        lista_cr = _ppp("critico") or _ppp("principal")
        cfg_cr   = lista_cr[0] if lista_cr else self.config

        log.info("ias_orquestrador.py", "_iniciar_critico", "Crítico iniciando revisão")
        self.ia_respondendo = True
        self._chat.set_digitando(True)
        if self._critico_thread is not None:
            self._encerrar_par(self._critico_thread, self._critico_worker)
            self._critico_thread = None
        if self._critico_worker is not None:
            self._critico_worker = None

        self._set_status("mdi.magnify", "Revisando...", "C")
        _t = QThread()
        _w = CriticoWorker(pergunta, resposta_ia, cfg_cr)
        self._critico_thread = _t
        self._critico_worker = _w
        # Salva contexto para os @Slot methods abaixo (evita lambda sem thread affinity)
        self._critico_pergunta = pergunta
        self._critico_resposta = resposta_ia
        _w.moveToThread(_t)
        self._diagnosticar_par("CRITIC", _t, _w, "CRITIC")
        _t.started.connect(_w.rodar)
        _w.critica_pronta.connect(self._on_critica_pronta_wrapper, Qt.ConnectionType.QueuedConnection)
        _w.erro.connect(self._on_critico_erro, Qt.ConnectionType.QueuedConnection)
        _t.finished.connect(lambda t=_t, w=_w: self._liberar_thread(t, w))
        _t.start()

    @Slot(str)
    def _on_critica_pronta_wrapper(self, texto: str):
        """Slot seguro — roda no GUI thread via QueuedConnection."""
        self._on_critico_pronto(texto, self._critico_pergunta, self._critico_resposta)

    @Slot(str)
    def _on_critico_erro(self, e: str):
        """Slot seguro — roda no GUI thread via QueuedConnection."""
        self._chat.append_mensagem("sistema", f"⚠ Crítico falhou: {e}")
        self._encerrar_par(self._critico_thread, self._critico_worker)
        self._critico_thread = None
        self._critico_worker = None
        self._iniciar_hen_apos_critico(self._critico_pergunta, self._critico_resposta)

    def _on_critico_pronto(self, critica: str, pergunta: str, resposta_ia: str):
        """Processa a crítica — APROVADO segue para hen?, REVISAR faz a IA rever."""
        log.ok("ias_orquestrador.py", "_on_critico_pronto", f"Crítica: {critica[:60]}")
        if (
            "REVISAR" in critica.upper()
            and not self._resposta_tem_ferramenta(resposta_ia)
        ):
            # Extrai o feedback da crítica
            linhas = [l.strip() for l in critica.splitlines() if l.strip()]
            feedback_linhas = []
            capturando = False
            for l in linhas:
                if l.upper().startswith("PROBLEMA:") or l.upper().startswith("CORREÇÃO:"):
                    capturando = True
                if capturando:
                    feedback_linhas.append(l)
            feedback = "\n".join(feedback_linhas) or critica.strip()
            self._set_status("mdi.refresh", "Revisando resposta...", "C")
            # Injeta a crítica no histórico e re-executa a IA (1 tentativa)
            self.historico_chat.append({
                "role": "user",
                "content": (
                    f"[REVISÃO AUTOMÁTICA — não mencione ao usuário]\n"
                    f"Sua resposta anterior contém um problema:\n{feedback}\n\n"
                    "Por favor, corrija e responda novamente de forma completa."
                )
            })
            self._em_revisao = True
            self._encerrar_par(self._critico_thread, self._critico_worker)
            self._critico_thread = None
            self._critico_worker = None
            self._iniciar_ia_direto()
        else:
            # APROVADO — segue para hen? (sempre, sem condição)
            self._set_status(None, "")
            self._encerrar_par(self._critico_thread, self._critico_worker)
            self._critico_thread = None
            self._critico_worker = None
            self._iniciar_hen_apos_critico(pergunta or "[análise automática]", resposta_ia)

    def _iniciar_hen_apos_critico(self, pergunta: str, resposta_ia: str):
        """Finaliza a revisão; o hen? agora é acionado somente pelo usuário."""
        self._finalizar_hen_pendente(resposta_ia)

    def _finalizar_hen_pendente(self, resposta_ia: str) -> None:
        """Libera o turno e deixa a análise hen? disponível para acionamento manual."""
        self._ultima_resposta_ia = resposta_ia
        self._set_status(None, "")
        self.ia_respondendo = False
        self._chat.set_digitando(False)
        self.hen_disponivel.emit(bool(resposta_ia.strip()))
        self._finalizar_loop_agente()
        self._drenar_mensagens_pendentes()

    def iniciar_hen_manual(self) -> None:
        """Analisa manualmente a última resposta da IA, sem criar uma nova mensagem."""
        if self.ia_respondendo:
            return
        resposta = self._ultima_resposta_ia.strip()
        if not resposta:
            return
        pergunta = self._ultima_msg_usuario or "[análise manual]"
        contexto = self._hen_interrogacao.contexto(
            pergunta,
            resposta,
            self.historico_chat,
        )
        self._hen_pergunta_atual = pergunta
        self._hen_resposta_atual = resposta
        self.hen_disponivel.emit(False)
        self._iniciar_hen(pergunta, resposta, contexto)

    # ── hen? ─────────────────────────────────────────────────────────────────

    def _iniciar_hen(
        self,
        pergunta: str,
        resposta_ia: str,
        contexto: str = "",
    ):
        """Dispara HenWorker em QThread separada."""
        try:
            from .hen_interrogacao.ias_hen_interrogacao import HenWorker
        except ModuleNotFoundError as exc:
            modulo_esperado = (
                f"{__package__}.hen_interrogacao.ias_hen_interrogacao"
            )
            if exc.name not in {
                f"{__package__}.hen_interrogacao",
                modulo_esperado,
            }:
                raise
            from .hen_interrogacao.ias_hen_interrogacao import HenWorker

            log.aviso(
                "ias_orquestrador.py",
                "_iniciar_hen",
                "Usando o caminho legado hen_interrogacao para o worker.",
            )
        except Exception as e:
            self._chat.append_mensagem("sistema", f"❌ hen? import erro: {e}")
            self._set_status(None, "")
            self.ia_respondendo = False
            self._chat.set_digitando(False)
            self._drenar_mensagens_pendentes()
            return

        log.info("ias_orquestrador.py", "_iniciar_hen", "hen? iniciando análise")
        self.ia_respondendo = True
        self._chat.set_digitando(True)
        self._set_status("mdi.help-circle", "Analisando...", "H")
        # Limpar thread/worker anteriores com deleteLater (evita GC em thread errada)
        if self._hen_thread is not None:
            self._encerrar_par(self._hen_thread, self._hen_worker)
            self._hen_thread = None
        if hasattr(self, "_hen_worker") and self._hen_worker is not None:
            self._hen_worker = None
        self._hen_thread = QThread()
        from ..ias_Config import provedor_para_papel as _ppp
        lista_hen = _ppp("hen")
        if not lista_hen:
            # Sem provedor hen? configurado — herda o principal
            lista_hen = _ppp("principal")
        cfg_hen = lista_hen[0] if lista_hen else self.config
        self._hen_worker = HenWorker(
            pergunta, resposta_ia, cfg_hen, contexto
        )
        self._hen_worker.moveToThread(self._hen_thread)
        self._diagnosticar_par("HEn", self._hen_thread, self._hen_worker, "HEn")
        self._hen_thread.started.connect(self._hen_worker.rodar)
        relay = getattr(self, "_hen_ui_relay", None)
        if relay is None:
            raise RuntimeError("Relay da interface do Hen não foi inicializado")
        self._hen_worker.analise_pronta.connect(
            relay.pronto, Qt.ConnectionType.QueuedConnection
        )
        self._hen_worker.erro.connect(
            relay.erro, Qt.ConnectionType.QueuedConnection
        )
        # A thread não pode ser encerrada no mesmo instante da emissão:
        # o retorno para o PainelIA é queued e precisa ser processado pelo
        # event loop da GUI antes do encerramento do par worker/thread.
        self._hen_thread.start()

    @Slot(str)
    def _on_hen_pronto(self, analise: str):
        """Slot seguro — roda no GUI thread via QueuedConnection."""
        log.ok("ias_orquestrador.py", "_on_hen_pronto", "hen? análise exibida")
        self._set_status(None, "")
        self._chat.adicionar_hen(analise)
        self._hen_interrogacao.registrar(
            getattr(self, "_hen_pergunta_atual", ""),
            getattr(self, "_hen_resposta_atual", ""),
            analise,
        )
        self._encerrar_par(self._hen_thread, self._hen_worker)
        self._hen_thread = None
        self._hen_worker = None
        self.ia_respondendo = False
        self._chat.set_digitando(False)
        self._drenar_mensagens_pendentes()

    @Slot(str)
    def _on_hen_erro(self, e: str):
        """Slot seguro — roda no GUI thread via QueuedConnection."""
        log.info("ias_orquestrador.py", "_on_hen_erro", f"hen? falhou: {e}")
        self._set_status(None, "")
        self._encerrar_par(self._hen_thread, self._hen_worker)
        self._hen_thread = None
        self._hen_worker = None
        self.ia_respondendo = False
        self._chat.set_digitando(False)
        self._drenar_mensagens_pendentes()

    # ── Parar geração ─────────────────────────────────────────────────────────

    def _parar_ia(self):
        """Para o IAWorker ativo imediatamente e libera o input."""
        self._run_cancelado = True
        try:
            self._cancelar_ferramentas()
        except Exception as exc:
            log.erro("ias_orquestrador.py", "_parar_ia", str(exc))
        _estava_preparando = bool(getattr(self, "_ia_preparando", False))
        if _estava_preparando:
            # A preparação lazy também é uma operação cancelável. Invalida
            # callbacks atrasados e libera o campo sem deixar uma mensagem
            # pendente que seria enviada para outro projeto.
            self._ia_preparando = False
            self._mensagem_pendente_preparacao = None
            self._arquivos_pendentes_preparacao.clear()
            self._contextos_pendentes_preparacao.clear()
            self._geracao_preparacao += 1
            _leitor = getattr(self, "_projeto_leitor_thread", None)
            _preparador = getattr(self, "_preparacao_thread", None)
            if _leitor is not None:
                try:
                    if _leitor.isRunning():
                        self._evento_ciclo_thread(
                            "QUIT_REQUESTED", _leitor,
                            getattr(self, "_projeto_leitor_worker", None)
                        )
                        _leitor.quit()
                except RuntimeError:
                    pass
            if _preparador is not None:
                try:
                    if _preparador.isRunning():
                        self._evento_ciclo_thread(
                            "QUIT_REQUESTED", _preparador,
                            getattr(self, "_preparacao_worker", None)
                        )
                        _preparador.quit()
                except RuntimeError:
                    pass
        # Mata todos os QProcess de HEN-RUN/HEN-GIT ativos — impede _ao_terminar
        # de relançar a IA depois que o processo termina naturalmente.
        for _lista in ("_procs_run", "_procs_git"):
            for _p in getattr(self, _lista, []):
                try:
                    _p.finished.disconnect()
                except Exception:
                    pass
                _p.terminate()
                if not _p.waitForFinished(500):
                    _p.kill()
        self._procs_run = []
        self._procs_git = []
        # IMP-05: desconecta GrafoWorker se estava ativo
        _grafo_ativo = self._grafo_worker
        if _grafo_ativo is not None:
            for sig in ("chunk_emitido", "resposta_completa", "hen_pronto", "planejador_pronto", "critico_pronto", "erro", "finalizado", "status_atualizado"):
                try:
                    getattr(_grafo_ativo, sig).disconnect()
                except Exception:
                    pass
            self._grafo_worker = None
            self._usando_grafo = False
        # IMP-15: desconecta sinais ANTES de cancelar — evita _on_fim() espúrio
        if self._worker is not None:
            for sig in ("resposta_chunk", "resposta_fim", "erro"):
                try:
                    getattr(self._worker, sig).disconnect()
                except Exception:
                    pass
            try:
                self._worker.cancelar()   # flag + fecha conn Ollama
            except Exception:
                pass
        if self._thread is not None:
            _worker_atual = self._worker or _grafo_ativo
            self._encerrar_par(self._thread, _worker_atual, timeout_ms=2000)
            self._thread = None
            self._worker = None

        # O botão vermelho também precisa interromper os estágios auxiliares.
        # Sem este bloco, Planejador/Crítico/hen? podiam continuar vivos
        # depois de a thread principal ser cancelada e emitir callbacks tardios.
        for _thread_attr, _worker_attr in (
            ("_planer_thread", "_planer_worker"),
            ("_critico_thread", "_critico_worker"),
            ("_hen_thread", "_hen_worker"),
            ("_faiss_thread", "_faiss_worker"),
        ):
            _t = getattr(self, _thread_attr, None)
            _w = getattr(self, _worker_attr, None)
            if _w is not None:
                for _sig in ("plano_pronto", "critica_pronta", "analise_pronta",
                             "erro", "finalizado"):
                    try:
                        getattr(_w, _sig).disconnect()
                    except Exception:
                        pass
            self._encerrar_par(_t, _w, timeout_ms=1500)
            setattr(self, _thread_attr, None)
            setattr(self, _worker_attr, None)
        self._chat.set_digitando(False)
        self._chat.append_mensagem(
            "sistema",
            "⛔ Preparação da IA interrompida."
            if _estava_preparando else "⛔ Geração interrompida.",
        )
        self.ia_respondendo = False
