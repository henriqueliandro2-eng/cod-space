# _MOTORES_/SAC/sac_documentador.py
"""
Gera documentação do projeto pasta por pasta.

Saídas:
  • _DOC_<pasta>.txt — dentro de cada pasta respectiva do projeto do usuário
  • PROJETO.md       — em <raiz_do_projeto>/.hen/sac/

IA: centralizada em sac_ia.chamar_ia().
    Prioridade: IA do computador (Ollama) → IA da rede (OpenRouter) → fallback estrutural.
"""

import json
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QThread
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from LOG_.log import log
from .sac_ia import chamar_ia, obter_prompt
_ARQ = "sac_documentador.py"

# Fallback usado quando o config não estiver disponível
_EXT_DOCAVEIS_PADRAO: frozenset = frozenset({
    ".py", ".md", ".txt", ".rst",
    ".html", ".htm", ".css", ".scss",
    ".js", ".ts", ".jsx", ".tsx",
    ".json", ".yaml", ".yml", ".toml",
    ".sh", ".bat", ".sql",
})

def _pastas_ignorar() -> set[str]:
    try:
        from .configuracao import sac_config_global
        cfg = sac_config_global()
        fixas  = set(cfg.obter("formatar", "pastas_fixas_ignorar", [
            ".venv", ".env", ".git", "__pycache__", "venv", "env",
            "node_modules", ".mypy_cache", ".pytest_cache", ".hen", ".hen",
        ]))
        extras = set(cfg.obter("formatar", "pastas_ignorar", []))

        return fixas | extras

    except Exception:

        return {
            "__pycache__", ".git", ".hen", ".hen", ".env",
            "venv", "env", ".venv", "node_modules", ".idea", ".vscode",
        }


def _arquivos_ignorar() -> set[str]:
    try:
        from .configuracao import sac_config_global
        return set(
            sac_config_global().obter("formatar", "arquivos_ignorar", [])
        )
    except Exception:
        return set()


# ══════════════════════════════════════════════════════════════════════════════
# Documentador
# ══════════════════════════════════════════════════════════════════════════════

class DocumentadorProjeto(QObject):
    progresso = Signal(str)
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def _chamar_ia(self, prompt: str, **kwargs):
        return chamar_ia(
            prompt, host=getattr(self._sac, "host", None), **kwargs
        )

    # ⚠️  função grande (94 linhas)
    def gerar_tudo(self):
        conhecimento = self._sac._conhecimento
        raiz: Path   = conhecimento.raiz

        if not raiz or not raiz.exists():
            msg = "Projeto não definido ou pasta inexistente"
            log.erro(_ARQ, "gerar_tudo", msg)
            self.erro.emit(msg)

            return

        pasta_sac_saida = conhecimento.pasta_sac
        log.info(_ARQ, "gerar_tudo", f"raiz={raiz}  saída SAC={pasta_sac_saida}")

        try:
            pasta_sac_saida.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            log.erro(_ARQ, "gerar_tudo", f"não foi possível criar .hen/sac/: {e}")
            self.erro.emit(f"Erro ao criar .hen/sac/: {e}")

            return

        pasta_sac_dados = conhecimento.pasta_dados
        indice  = self._carregar_json(pasta_sac_dados / "indice.json")
        modulos = self._carregar_json(pasta_sac_dados / "modulos.json")

        if not indice:
            log.info(_ARQ, "gerar_tudo", "indice.json vazio — varrendo projeto ao vivo...")
            self.progresso.emit("Indexando projeto...")
            indice = self._varrer_ao_vivo(raiz)
            log.info(_ARQ, "gerar_tudo", f"varredura ao vivo concluída: {len(indice)} arquivo(s)")

        log.info(_ARQ, "gerar_tudo", f"indice={len(indice)} arquivos  modulos={len(modulos)}")

        pastas_ignorar = _pastas_ignorar()

        # agrupa arquivos por pasta
        pastas: dict[str, list[dict]] = {}
        for caminho_rel, dados in indice.items():
            pasta = str(Path(caminho_rel).parent)
            if pasta == ".":
                pasta = "raiz"
            pastas.setdefault(pasta, []).append({
                "arquivo": Path(caminho_rel).name,
                "linhas":  dados.get("linhas", 0),
                "funcoes": dados.get("funcoes", []),
                "classes": dados.get("classes", []),
            })

        # ── Pastas sem .py: varre filesystem p/ incluir docs/, site/, raiz, etc ──
        try:
            from .configuracao import sac_config_global
            _cfg      = sac_config_global()
            _ext_raw  = _cfg.obter("documentador", "extensoes_docaveis", [])
            _min_arqs = int(_cfg.obter("documentador", "min_arquivos_pasta", 1))
            _EXTENSOES_DOCAVEIS = set(_ext_raw) if _ext_raw else _EXT_DOCAVEIS_PADRAO
        except Exception:
            _EXTENSOES_DOCAVEIS = _EXT_DOCAVEIS_PADRAO
            _min_arqs = 1
        _NOMES_IGNORAR_FS    = {"_DOC_", "_STATUS_", ".DS_Store"}  # fundamental — não vai pro config
        _NOMES_FIXOS_IGNORAR = pastas_ignorar                       # já lê do config via _pastas_ignorar()

        def _e_venv(pasta: Path) -> bool:
            """Detecta ambiente virtual por conteúdo, não por nome."""
            return (
                (pasta / "pyvenv.cfg").exists()
                or (pasta / "Scripts" / "python.exe").exists()
                or (pasta / "bin" / "python").exists()
                or (pasta / "bin" / "python3").exists()
            )

        def _pasta_ignorada(rel: str, pasta_abs: Path | None = None) -> bool:
            partes = rel.replace("\\", "/").split("/")
            if any(parte in _NOMES_FIXOS_IGNORAR for parte in partes):
                return True
            # detecta venv por qualquer nome (pyvenv.cfg dentro)
            if pasta_abs and _e_venv(pasta_abs):
                return True
            return False

        # raiz sem Python
        if "raiz" not in pastas:
            arqs_raiz = [
                f for f in sorted(raiz.iterdir())
                if f.is_file()
                and (f.suffix in _EXTENSOES_DOCAVEIS or f.name in {"Procfile", "Makefile", "Dockerfile"})
                and not any(f.name.startswith(p) for p in _NOMES_IGNORAR_FS)
            ]
            if arqs_raiz and len(arqs_raiz) >= _min_arqs:
                pastas["raiz"] = [
                    {"arquivo": f.name,
                     "linhas": len(f.read_text(encoding="utf-8", errors="ignore").splitlines()),
                     "funcoes": [], "classes": []}
                    for f in arqs_raiz
                ]

        # subpastas que ficaram fora do índice
        try:
            todas_subpastas = [s for s in sorted(raiz.rglob("*")) if s.is_dir()]
        except Exception:
            todas_subpastas = []
        for sub in todas_subpastas:
            try:
                rel = str(sub.relative_to(raiz))
            except ValueError:
                continue
            rel_norm = rel.replace("\\", "/")
            if rel_norm in pastas or _pasta_ignorada(rel_norm, sub):
                continue
            try:
                arqs_sub = [
                    f for f in sorted(sub.iterdir())
                    if f.is_file()
                    and (f.suffix in _EXTENSOES_DOCAVEIS or f.name in {"Procfile", "Makefile", "Dockerfile"})
                    and not any(f.name.startswith(p) for p in _NOMES_IGNORAR_FS)
                ]
            except PermissionError:
                continue
            if not arqs_sub or len(arqs_sub) < _min_arqs:
                continue
            pastas[rel_norm] = [
                {"arquivo": f.name,
                 "linhas": len(f.read_text(encoding="utf-8", errors="ignore").splitlines()),
                 "funcoes": [], "classes": []}
                for f in arqs_sub
            ]

        log.info(_ARQ, "gerar_tudo", f"{len(pastas)} pasta(s) a documentar")
        resumos_pastas: dict[str, str] = {}

        for pasta_rel, arquivos in sorted(pastas.items()):
            if any(p in pasta_rel for p in pastas_ignorar):
                log.info(_ARQ, "gerar_tudo", f"ignorando: {pasta_rel}")
                continue

            self.progresso.emit(f"Documentando {pasta_rel}...")
            log.info(_ARQ, "gerar_tudo", f"→ {pasta_rel} ({len(arquivos)} arq)")

            descricao = self._descrever_pasta(pasta_rel, arquivos)
            resumos_pastas[pasta_rel] = descricao

            conteudo = self._montar_doc_pasta(pasta_rel, arquivos, descricao)

            # ── Destino correto: dentro da pasta do usuário, não em .sac/ ──
            nome_base = pasta_rel.replace("/", "_").replace("\\", "_")
            nome_arq  = f"_DOC_{nome_base}.txt"

            if pasta_rel == "raiz":
                # Raiz: _DOC_<nome_projeto>.txt em .hen/sac/ (não na raiz do projeto)
                destino = pasta_sac_saida / f"_DOC_{raiz.name}.txt"
            else:
                pasta_real = raiz / pasta_rel
                destino    = pasta_real / nome_arq
            # ──────────────────────────────────────────────────────────────────

            try:
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_text(conteudo, encoding="utf-8")
                self.progresso.emit(f"  ✓ {destino.relative_to(raiz)}")
                log.ok(_ARQ, "gerar_tudo", f"salvo: {destino.relative_to(raiz)}")
            except Exception as e:
                log.erro(_ARQ, "gerar_tudo", f"erro ao salvar {nome_arq}: {e}")
                self.progresso.emit(f"  ✗ Erro em {pasta_rel}: {e}")

            # IMP-C: gera _STATUS_<pasta>.txt junto com o _DOC_
            status_txt = self._gerar_status_pasta(
                pasta_rel, arquivos,
                destino_nome=f".hen/sac/_RESUMO_{raiz.name}.txt" if pasta_rel == "raiz" else None,
            )
            if pasta_rel == "raiz":
                # Raiz: _RESUMO_<nome_projeto>.txt em .hen/sac/ (não na raiz do projeto)
                destino_resumo = pasta_sac_saida / f"_RESUMO_{raiz.name}.txt"
                try:
                    destino_resumo.write_text(status_txt, encoding="utf-8")
                    self.progresso.emit(f"  ✓ _RESUMO_{raiz.name}.txt")
                    log.ok(_ARQ, "gerar_tudo", f"_RESUMO_{raiz.name}.txt salvo")
                except Exception as exc:
                    log.erro(_ARQ, "gerar_tudo", f"erro ao salvar _RESUMO_{raiz.name}.txt: {exc}")
            else:
                self.progresso.emit(f"  → _STATUS_{nome_base}.txt...")
                self._salvar_status(pasta_rel, raiz, status_txt)

        self.progresso.emit("Gerando PROJETO.md...")
        log.info(_ARQ, "gerar_tudo", "montando PROJETO.md")
        projeto_md   = self._montar_projeto(raiz, indice, resumos_pastas)
        destino_proj = pasta_sac_saida / "PROJETO.md"

        try:
            destino_proj.write_text(projeto_md, encoding="utf-8")
            self.progresso.emit("✓ .hen/sac/PROJETO.md gerado")
            log.ok(_ARQ, "gerar_tudo", "PROJETO.md salvo")
        except Exception as e:
            log.erro(_ARQ, "gerar_tudo", f"erro ao salvar PROJETO.md: {e}")
            self.progresso.emit(f"✗ Erro em PROJETO.md: {e}")

        log.ok(_ARQ, "gerar_tudo", f"documentação concluída → {destino_proj}")
        self.concluido.emit(str(destino_proj))

    # ── helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _varrer_ao_vivo(raiz: Path) -> dict:
        """Varre .py do projeto quando indice.json está vazio (antes do primeiro Analisar).
        Seguro: já executa dentro de DocumentarThread (QThread separado).
        """
        import os as _os
        from .sac_indice import _varrer_arquivo, PASTAS_EXCLUIDAS
        indice: dict = {}
        pastas_ignoradas = PASTAS_EXCLUIDAS | _pastas_ignorar()
        arquivos_ignorados = _arquivos_ignorar()
        pendentes = [raiz]
        while pendentes:
            pasta = pendentes.pop()
            try:
                entradas = list(_os.scandir(pasta))
            except PermissionError:
                continue
            for entry in entradas:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in pastas_ignoradas:
                        pendentes.append(Path(entry.path))
                elif (
                    entry.name.endswith(".py")
                    and entry.name not in arquivos_ignorados
                ):
                    p = Path(entry.path)
                    try:
                        chave = str(p.relative_to(raiz))
                        indice[chave] = _varrer_arquivo(p)
                    except Exception:
                        pass
        return indice

    @staticmethod
    def _carregar_json(path: Path) -> dict:
        if not path.exists():

            return {}

        try:

            return json.loads(path.read_text(encoding="utf-8"))

        except Exception:

            return {}

    def _descrever_pasta(self, pasta_rel: str, arquivos: list[dict]) -> str:
        """
        Pede à IA um bloco estruturado com 8 seções (IMP-B).
        Usa obter_prompt("documentador", "doc_pasta") para permitir customização.
        Retorna a resposta bruta da IA (ou fallback estrutural se indisponível).
        """
        linhas_resumo = []
        for arq in arquivos:
            fns = ", ".join(f["nome"] for f in arq["funcoes"][:8])
            cls = ", ".join(c["nome"] for c in arq["classes"][:4])
            partes = []
            if fns:
                partes.append(f"funções: {fns}")
            if cls:
                partes.append(f"classes: {cls}")
            extra = f" ({', '.join(partes)})" if partes else ""
            linhas_resumo.append(f"- {arq['arquivo']} ({arq['linhas']} linhas){extra}")

        resumo_txt = "\n".join(linhas_resumo[:20])

        # IMP-A: usa prompt editável; IMP-B: template já inclui 8 seções
        template = obter_prompt("documentador", "doc_pasta")
        prompt = template.format(pasta=pasta_rel, arquivos=resumo_txt)

        # Adiciona seções opcionais SINAIS / API e INTEGRAÇÕES (IMP-B)
        prompt += (
            "\n\nSINAIS / API PÚBLICA (opcional)\n"
            "Sinais Qt e métodos públicos expostos para outros módulos. "
            "Se não houver: 'Esta pasta não expõe sinais externos.'\n\n"
            "INTEGRAÇÕES (opcional)\n"
            "O que esta pasta importa de outras pastas do projeto."
        )

        system = (
            "Você é um documentador técnico de projetos de software. "
            "O projeto pode usar qualquer linguagem (Python, JS, TS, HTML, CSS, etc.). "
            "Responda APENAS com o bloco solicitado, no formato exato pedido. "
            "Nunca adicione introdução, conclusão ou texto fora do formato."
        )

        resposta = self._chamar_ia(prompt, max_tokens=700, system_prompt=system)
        if resposta and ("OBJETIVO" in resposta or "RESPONSABILIDADES" in resposta):
            return resposta.strip()

        # Fallback estrutural sem IA
        total_fns = sum(len(a["funcoes"]) for a in arquivos)
        total_cls = sum(len(a["classes"]) for a in arquivos)

        return (
            f"OBJETIVO\n"
            f"Pasta com {len(arquivos)} arquivo(s), {total_fns} função(ões) "
            f"e {total_cls} classe(s). Documentação gerada sem IA.\n\n"
            f"RESPONSABILIDADES\n"
            + "\n".join(
                f"- {arq['arquivo']}"
                + (f" — {arq['funcoes'][0]['nome']}" if arq["funcoes"] else "")
                for arq in arquivos[:6]
            )
        )

    # Mapeamento de aliases de seção → chave interna
    _SECOES_MAP = {
        "OBJETIVO":           "objetivo",
        "OBJETIVO:":          "objetivo",
        "DESCRICAO":          "objetivo",    # retrocompat
        "DESCRIÇÃO":          "objetivo",    # retrocompat
        "RESPONSABILIDADES":  "resp",
        "RESPONSABILIDADES:": "resp",
        "FLUXO INTERNO":      "fluxo",
        "FLUXO INTERNO:":     "fluxo",
        "SINAIS / API PÚBLICA":"api",
        "SINAIS / API PUBLICA":"api",
        "SINAIS_API":         "api",
        "SINAIS/API":         "api",
        "INTEGRAÇÕES":        "integracoes",
        "INTEGRACOES":        "integracoes",
        "INTEGRAÇÕES:":       "integracoes",
        "REGRAS":             "regras",
        "REGRAS:":            "regras",
        "OBSERVAÇÕES":        "obs",
        "OBSERVACOES":        "obs",
        "OBSERVAÇÕES:":       "obs",
    }

    def _montar_doc_pasta(self, pasta_rel: str, arquivos: list[dict], descricao: str) -> str:
        """
        Monta o _DOC_<pasta>.txt com 8 seções (IMP-B):
          OBJETIVO / RESPONSABILIDADES (da IA) +
          ARQUIVOS (do índice AST) +
          FLUXO INTERNO / SINAIS/API / INTEGRAÇÕES / REGRAS / OBSERVAÇÕES (da IA).
        """
        from datetime import datetime
        sep  = "=" * 60
        dash = "─" * 60
        total_linhas = sum(a["linhas"] for a in arquivos)
        total_fns    = sum(len(a["funcoes"]) for a in arquivos)
        total_cls    = sum(len(a["classes"]) for a in arquivos)
        agora        = datetime.now().strftime("%d/%m/%Y %H:%M")
        _NAO_GERADO  = "  [INFORMAÇÃO NÃO CONFIRMADA — seção não gerada]\n"

        # ── Parser de seções da resposta da IA ───────────────────────────────
        blocos: dict[str, str] = {k: "" for k in
                                  ("objetivo","resp","fluxo","api","integracoes","regras","obs")}
        secao_atual = None
        for linha in descricao.splitlines():
            chave = self._SECOES_MAP.get(linha.strip().upper())
            if chave:
                secao_atual = chave
                continue
            if secao_atual and linha.strip():
                blocos[secao_atual] += f"  {linha.strip()}\n"

        # ── Cabeçalho ────────────────────────────────────────────────────────
        txt  = f"{sep}\n  {pasta_rel}\n{sep}\n"
        txt += f"  Última atualização: {agora} (gerado pelo SAC)\n\n"

        # ── OBJETIVO ─────────────────────────────────────────────────────────
        txt += f"{dash}\n  OBJETIVO\n{dash}\n\n"
        txt += blocos["objetivo"] if blocos["objetivo"] else _NAO_GERADO
        txt += "\n"

        # ── RESPONSABILIDADES ─────────────────────────────────────────────────
        txt += f"{dash}\n  RESPONSABILIDADES\n{dash}\n\n"
        if blocos["resp"]:
            for linha in blocos["resp"].splitlines():
                l = linha.strip()
                txt += (f"  {l}\n" if l.startswith(("•","- ","-")) else f"  • {l}\n")
        else:
            txt += _NAO_GERADO
        txt += "\n"

        # ── Estatísticas inline ───────────────────────────────────────────────
        txt += (
            f"  {len(arquivos)} arquivo(s)  |  "
            f"{total_fns} função(ões)  |  "
            f"{total_cls} classe(s)  |  "
            f"{total_linhas} linhas\n\n"
        )

        # ── ARQUIVOS (do índice AST — não vem da IA) ──────────────────────────
        txt += f"{dash}\n  ARQUIVOS\n{dash}\n\n"
        for arq in sorted(arquivos, key=lambda a: a["arquivo"]):
            txt += f"  {arq['arquivo']}  ({arq['linhas']} linhas)\n"
            if arq["classes"]:
                nomes = ", ".join(c["nome"] for c in arq["classes"])
                txt += f"    Classes  : {nomes}\n"
            if arq["funcoes"]:
                txt += "    Funções  :\n"
                for fn in arq["funcoes"]:
                    desc_fn = fn.get("descricao", "")
                    if desc_fn and desc_fn != "Sem descrição":
                        txt += f"      • {fn['nome']} — {desc_fn}\n"
                    else:
                        txt += f"      • {fn['nome']}\n"
            txt += "\n"

        # ── FLUXO INTERNO ─────────────────────────────────────────────────────
        txt += f"{dash}\n  FLUXO INTERNO\n{dash}\n\n"
        txt += blocos["fluxo"] if blocos["fluxo"] else _NAO_GERADO
        txt += "\n"

        # ── SINAIS / API PÚBLICA ──────────────────────────────────────────────
        txt += f"{dash}\n  SINAIS / API PÚBLICA\n{dash}\n\n"
        txt += blocos["api"] if blocos["api"] else "  Esta pasta não expõe sinais externos.\n"
        txt += "\n"

        # ── INTEGRAÇÕES ───────────────────────────────────────────────────────
        txt += f"{dash}\n  INTEGRAÇÕES\n{dash}\n\n"
        txt += blocos["integracoes"] if blocos["integracoes"] else _NAO_GERADO
        txt += "\n"

        # ── REGRAS ────────────────────────────────────────────────────────────
        txt += f"{dash}\n  REGRAS\n{dash}\n\n"
        txt += blocos["regras"] if blocos["regras"] else _NAO_GERADO
        txt += "\n"

        # ── OBSERVAÇÕES ───────────────────────────────────────────────────────
        txt += f"{dash}\n  OBSERVAÇÕES\n{dash}\n\n"
        txt += blocos["obs"] if blocos["obs"] else _NAO_GERADO
        txt += "\n"

        return txt

    # ── IMP-C: geração de _STATUS_<pasta>.txt ────────────────────────────────

    def _gerar_status_pasta(self, pasta_rel: str, arquivos: list[dict],
                            destino_nome: str | None = None) -> str:
        """Gera o conteúdo completo de _STATUS_<pasta>.txt a partir dos dados do AST.

        destino_nome: caminho exibido no cabeçalho do arquivo. Se None, usa o padrão
                      <pasta_rel>/_STATUS_<pasta_rel>.txt (comportamento original).
        """
        from datetime import datetime
        agora  = datetime.now().strftime("%d/%m/%Y %H:%M")
        linha1 = "━" * 74
        linha2 = "─" * 26
        _MARCADOR = "gerado pelo SAC"

        implementado: list[str] = []
        pendente:     list[str] = []
        problemas:    list[str] = []

        for arq in arquivos:
            nome = arq["arquivo"]
            # PROBLEMAS: arquivos grandes
            if arq["linhas"] > 500:
                problemas.append(f"• {nome} — {arq['linhas']} linhas (acima de 500)")
            # Classes e funções
            for cls in arq.get("classes", []):
                doc = cls.get("docstring") or ""
                if doc and doc != "Sem descrição":
                    implementado.append(f"• {nome} — {cls['nome']}: {doc[:80]}")
                else:
                    pendente.append(f"1. {nome} → {cls['nome']} — adicionar docstring")
            for fn in arq.get("funcoes", []):
                doc = fn.get("descricao") or fn.get("docstring") or ""
                if doc and doc != "Sem descrição":
                    implementado.append(f"• {nome} — {fn['nome']}(): {doc[:80]}")
                else:
                    pendente.append(f"1. {nome} → {fn['nome']}() — adicionar docstring")

        # REGRAS via IA (prompt curto)
        lista_arqs = ", ".join(a["arquivo"] for a in arquivos[:8])
        prompt_regras = (
            f"Liste 2 a 3 regras críticas que nunca devem ser violadas no módulo "
            f"\'{pasta_rel}\' com os arquivos: {lista_arqs}. "
            "Uma regra por linha, começando com '• '. Sem markdown, sem explicação extra."
        )
        regras_txt = self._chamar_ia(prompt_regras, max_tokens=200) or ""

        # Monta o arquivo
        cabecalho = destino_nome or f"{pasta_rel}/_STATUS_{pasta_rel.replace('/', '_')}.txt"
        txt  = f"# 📁 {cabecalho}\n"
        txt += f"{linha1}\n"
        txt += f"  {pasta_rel} — STATUS DO MÓDULO\n"
        txt += f"  Última atualização: {agora} ({_MARCADOR} hen IDE)\n"
        txt += f"{linha1}\n\n"

        txt += f"IMPLEMENTADO  ✅\n{linha2}\n"
        txt += ("\n".join(implementado[:20]) + "\n") if implementado else "  (nenhum item com docstring)\n"
        txt += "\n"

        txt += f"PROBLEMAS CONHECIDOS  ⚠️\n{linha2}\n"
        txt += ("\n".join(problemas[:10]) + "\n") if problemas else "  (nenhum problema detectado)\n"
        txt += "\n"

        txt += f"PENDENTE / PRÓXIMA ORDEM  🔲\n{linha2}\n"
        txt += ("\n".join(pendente[:15]) + "\n") if pendente else "  (todos os itens documentados)\n"
        txt += "\n"

        txt += f"REGRAS CRÍTICAS DESTE MÓDULO\n{linha2}\n"
        txt += (regras_txt.strip() + "\n") if regras_txt.strip() else "  (não gerado)\n"
        txt += "\n"

        txt += f"--- {agora} ({_MARCADOR}) ---\n"
        txt += f"✅ Arquivo gerado automaticamente por sac_documentador.py\n"

        return txt

    def _salvar_status(self, pasta_rel: str, raiz: Path, conteudo: str):
        """Salva _STATUS_<pasta>.txt respeitando edições manuais do usuário."""
        _MARCADOR = "gerado pelo SAC"
        nome_base = pasta_rel.replace("/", "_").replace("\\", "_")
        nome_arq  = f"_STATUS_{nome_base}.txt"
        destino   = (raiz if pasta_rel == "raiz" else raiz / pasta_rel) / nome_arq

        if destino.exists():
            try:
                existente = destino.read_text(encoding="utf-8")
                if _MARCADOR not in existente:
                    log.aviso(_ARQ, "_salvar_status",
                              f"Ignorando {nome_arq} — editado manualmente pelo usuário")
                    return
            except Exception:
                pass

        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(conteudo, encoding="utf-8")
            log.ok(_ARQ, "_salvar_status", f"Salvo: {destino.relative_to(raiz)}")
        except Exception as exc:
            log.erro(_ARQ, "_salvar_status", f"Erro ao salvar {nome_arq}: {exc}")

    # ── Produtos novos (README GitHub + Estrutura do Site) ────────────────────

    def gerar_performance(self, raiz: Path, pasta_sac: Path) -> str | None:
        """
        Atualiza _DOC_PERFORMANCE.txt em .hen/sac/ com base nas notas da sessão.
        Lê NOTAS.txt, NOTAS.hen ou o nome legado NOTAS.hen.
        Retorna o caminho do arquivo salvo, ou None se não houve nada a registrar.
        """
        perf_path = pasta_sac / "_DOC_PERFORMANCE.txt"
        doc_atual = perf_path.read_text(encoding="utf-8") if perf_path.exists() else ""

        # Lê os nomes atuais e legados do arquivo de notas.
        notas_txt = ""
        for nome_notas in ("NOTAS.txt", "NOTAS.hen", "NOTAS.hen"):
            p = pasta_sac / nome_notas
            if p.exists():
                notas_txt = p.read_text(encoding="utf-8").strip()
                break
        if not notas_txt:
            notas_txt = "(sem notas do usuário)"

        template = obter_prompt("performance", "atualizar")
        prompt   = template.format(
            nome=raiz.name,
            doc_atual=doc_atual[-3000:] if doc_atual else "(arquivo ainda não existe — criar do zero)",
            notas=notas_txt[:2000],
        )
        system = (
            "Você é um engenheiro sênior especialista em performance e debugging. "
            "Registre apenas o que foi mencionado nas notas do usuário. "
            "Nunca invente código, bugs ou fixes fictícios. "
            "Se não houver nada relevante de performance nas notas: responda apenas 'SEM_ALTERACAO'."
        )
        resposta = self._chamar_ia(prompt, max_tokens=1500, system_prompt=system)

        if not resposta:
            log.aviso(_ARQ, "gerar_performance", "IA não retornou resposta")
            return None

        if "SEM_ALTERACAO" in resposta:
            log.info(_ARQ, "gerar_performance",
                     "Nenhuma informação de performance detectada nas notas — arquivo não alterado")
            return None

        try:
            pasta_sac.mkdir(parents=True, exist_ok=True)
            perf_path.write_text(resposta, encoding="utf-8")
            log.ok(_ARQ, "gerar_performance", f"_DOC_PERFORMANCE.txt atualizado em {perf_path}")
            return str(perf_path)
        except Exception as exc:
            log.erro(_ARQ, "gerar_performance", str(exc))
            return None

    def gerar_readme_github(self, raiz: Path, indice: dict, modulos: dict) -> str | None:
        """
        Gera README_GITHUB.md em .hen/sac/ usando prompt editável.
        Retorna o caminho salvo ou None em caso de erro.
        """
        nome_proj = raiz.name
        estrutura = "\n".join(
            f"- `{p}`: {d.get('descricao', '')[:100]}"
            for p, d in list(modulos.items())[:16]
            if isinstance(d, dict)
        )
        # Tecnologias: imports externos mais frequentes do índice
        freq: dict[str, int] = {}
        for dados in indice.values():
            if not isinstance(dados, dict):
                continue
            for imp in dados.get("imports_externos", []):
                freq[imp] = freq.get(imp, 0) + 1
        tecnologias = ", ".join(sorted(freq, key=lambda k: -freq[k])[:12])

        template  = obter_prompt("documentador", "readme_github")
        prompt    = template.format(nome=nome_proj, estrutura=estrutura,
                                    tecnologias=tecnologias or "não detectadas")
        _system_readme = (
            "Você é um redator técnico especialista em READMEs de projetos de software. "
            "Use apenas os dados fornecidos. Nunca invente arquivos, módulos, funções "
            "ou dependências que não foram listados. Responda apenas com o conteúdo "
            "do README.md, sem explicações adicionais."
        )
        resposta = self._chamar_ia(
            prompt, max_tokens=1200, system_prompt=_system_readme
        )
        if not resposta:
            log.erro(_ARQ, "gerar_readme_github", "IA não retornou resposta")
            return None

        destino = raiz / "README.md"
        try:
            destino.write_text(resposta, encoding="utf-8")
            log.ok(_ARQ, "gerar_readme_github", f"README.md salvo em {destino}")
            return str(destino)
        except Exception as exc:
            log.erro(_ARQ, "gerar_readme_github", str(exc))
            return None

    def gerar_estrutura_site(self, raiz: Path, indice: dict, modulos: dict) -> str | None:
        """
        Gera ESTRUTURA_SITE.txt em .hen/sac/ — briefing para site de docs.
        Retorna o caminho salvo ou None em caso de erro.
        """
        nome_proj = raiz.name
        modulos_com_descricao = "\n".join(
            f"- `{p}`: {d.get('descricao', '')[:120]}"
            for p, d in list(modulos.items())[:20]
            if isinstance(d, dict)
        )
        template = obter_prompt("documentador", "doc_site")
        prompt   = template.format(nome=nome_proj, modulos_com_descricao=modulos_com_descricao)
        _system_site = (
            "Você é um arquiteto de documentação técnica. "
            "Use apenas os módulos fornecidos. Nunca invente módulos ou funcionalidades "
            "que não foram listados. Siga o formato exato pedido no prompt. "
            "Sem texto extra fora do formato."
        )
        resposta = self._chamar_ia(
            prompt, max_tokens=1200, system_prompt=_system_site
        )
        if not resposta:
            log.erro(_ARQ, "gerar_estrutura_site", "IA não retornou resposta")
            return None

        destino = raiz / ".hen" / "sac" / "ESTRUTURA_SITE.txt"
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(resposta, encoding="utf-8")
            log.ok(_ARQ, "gerar_estrutura_site", f"ESTRUTURA_SITE.txt salvo em {destino}")
            return str(destino)
        except Exception as exc:
            log.erro(_ARQ, "gerar_estrutura_site", str(exc))
            return None

    def _montar_projeto(self, raiz: Path, indice: dict, resumos: dict[str, str]) -> str:
        total_arqs = len(indice)
        total_fns  = sum(len(v.get("funcoes", [])) for v in indice.values())
        total_cls  = sum(len(v.get("classes", [])) for v in indice.values())
        total_lin  = sum(v.get("linhas", 0) for v in indice.values())
        nome_proj  = raiz.name

        estrutura_txt = "\n".join(
            f"- `{pasta}`: {desc[:120]}"
            for pasta, desc in list(resumos.items())[:12]
        )
        template_proj = obter_prompt("documentador", "resumo_projeto")
        prompt_proj   = template_proj.format(nome=nome_proj, estrutura=estrutura_txt)

        descricao_proj = self._chamar_ia(prompt_proj, max_tokens=600) or (
            f"Projeto Python com {total_arqs} arquivos distribuídos em "
            f"{len(resumos)} pasta(s)."
        )

        md  = f"# {nome_proj}\n\n"
        md += f"{descricao_proj}\n\n"
        md += "---\n\n"
        md += (
            f"**{total_arqs} arquivos** · "
            f"**{total_fns} funções** · "
            f"**{total_cls} classes** · "
            f"**{total_lin} linhas**\n\n"
        )
        md += "## Módulos\n\n"

        for pasta, desc in sorted(resumos.items()):
            md += f"### `{pasta}`\n\n"
            md += f"{desc}\n\n"

        md += "---\n\n"
        md += "_Gerado pelo SAC — hen IDE_\n"

        return md

# ══════════════════════════════════════════════════════════════════════════════
# QThread wrapper
# ══════════════════════════════════════════════════════════════════════════════

class DocumentarThread(_ThreadSegura):
    progresso = Signal(str)
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def run(self):
        doc = DocumentadorProjeto(self._sac)
        doc.progresso.connect(self.progresso)
        doc.concluido.connect(self.concluido)
        doc.erro.connect(self.erro)
        doc.gerar_tudo()
