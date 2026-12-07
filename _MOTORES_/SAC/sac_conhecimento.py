# _MOTORES_/SAC/sac_conhecimento.py
from datetime import datetime
import json
import os
import shutil
from pathlib import Path
from LOG_.log import log
TEMPLATE_PROJETO = """\
# [Nome do Projeto]

## Objetivo
<!-- Descreva aqui em 2-3 frases o que este projeto faz e qual problema resolve -->

## Estado atual
<!-- Ex: Em desenvolvimento — 30% concluído -->

## Tecnologias principais
<!-- Preenchido automaticamente pelo SAC -->

## Próximos passos
<!-- O que você pretende fazer a seguir -->

## Notas importantes
<!-- Qualquer coisa que você quer que a IA saiba sobre o projeto -->
"""

TEMPLATE_DECISOES = """\
# Decisões do Projeto

<!-- Registre aqui as decisões importantes que você tomou -->
<!-- A IA nunca vai modificar este arquivo — é 100% seu -->

## [Data] — [Título da decisão]
**Decisão:** O que foi decidido
**Motivo:** Por que foi escolhido assim
**Alternativas descartadas:** O que foi considerado e rejeitado

---

## Exemplo:
## 2026-06-01 — Estrutura de pastas do projeto
**Decisão:** Cada módulo da IDE tem sua própria pasta com prefixo _NOME_
**Motivo:** Organização visual clara, fácil de navegar
**Alternativas descartadas:** Tudo numa pasta só (difícil manter), por tipo de arquivo (mistura responsabilidades)
"""

ESTADO_PADRAO = {
    "ultima_indexacao": None,
    "arquivos_indexados": 0,
    "ultima_analise": None,
    "versao_sac": "1.0",
    "projeto_path": None,
}

def _pastas_ignorar() -> set[str]:
    try:
        from .configuracao import sac_config_global
        cfg = sac_config_global()
        fixas  = set(cfg.obter("formatar", "pastas_fixas_ignorar", [
            ".venv", ".git", "__pycache__", "venv", "node_modules",
            ".mypy_cache", ".pytest_cache", ".hen", ".hen",
        ]))
        extras = set(cfg.obter("formatar", "pastas_ignorar", []))

        return fixas | extras

    except Exception:

        return {

            ".git", ".hen", ".hen", "__pycache__", ".venv", "venv",
            "node_modules", ".mypy_cache", ".pytest_cache",
        }

class GerenciadorConhecimento:
    """
    Mantém os dados do SAC — Sistema de Análise e Conhecimento — em:
      .hen/sac/  — JSON, histórico, projeto.md, decisoes.md, PROJETO.md, etc.

    Dados antigos em .hen/nucleo/ são copiados sem sobrescrever arquivos novos.
    """

    def __init__(self):
        self._pasta_sac: Path | None = None
        self._pasta_dados:  Path | None = None   # subpasta _dados_/ — arquivos internos da IDE
        self._projeto_path: Path | None = None

    @property
    def _pasta_nucleo(self) -> Path | None:
        """Alias privado legado; o caminho ativo pertence ao SAC."""
        return self._pasta_sac

    @_pasta_nucleo.setter
    def _pasta_nucleo(self, caminho: Path | None):
        self._pasta_sac = caminho

    @property
    def raiz(self) -> Path | None:

        return self._projeto_path

    @property
    def pasta_nucleo(self) -> Path | None:
        """Alias público antigo. Prefira pasta_sac."""
        return self._pasta_sac

    @property
    def pasta_sac(self) -> Path | None:
        """Pasta atual dos documentos e dados do SAC."""
        return self._pasta_sac

    @property
    def pasta_dados(self) -> Path | None:
        """Subpasta _dados_/ dentro de .hen/sac/ — arquivos internos do SAC."""

        return self._pasta_dados

    def definir_projeto(self, projeto_path: str | Path | None):
        """Só memoriza o caminho do projeto — NÃO cria .hen/sac/ ainda.
        A pasta só é criada de verdade na primeira escrita real (quando o
        usuário clica em 'Analisar' na aba SAC), via _garantir_pasta_sac().
        Abrir um projeto não pode ter efeito colateral em disco."""
        self._projeto_path = Path(projeto_path) if projeto_path else None
        if self._projeto_path is None:
            self._pasta_sac = None
            self._pasta_dados = None
            return
        self._pasta_sac = self._projeto_path / ".hen" / "sac"
        self._pasta_dados = self._pasta_sac / "_dados_"

    def _garantir_pasta_sac(self):
        """Cria .hen/sac/ e seus arquivos padrão se ainda não existirem.
        Chamado sob demanda por todo método que efetivamente grava algo —
        nunca por definir_projeto (isso rodaria toda vez que um projeto é
        aberto, mesmo que o usuário nunca use o SAC)."""
        if not self._pasta_sac:

            return

        self._migrar_dados_legados()
        os.makedirs(self._pasta_sac, exist_ok=True)
        os.makedirs(self._pasta_dados,  exist_ok=True)

        self._criar_se_nao_existe_em(self._pasta_sac, "projeto.md",  TEMPLATE_PROJETO)
        self._criar_se_nao_existe_em(self._pasta_sac, "decisoes.md", TEMPLATE_DECISOES)
        self._criar_se_nao_existe_em(self._pasta_dados,  "historico.md", "# Histórico do Projeto\n\n*Nenhum registro ainda.*\n")

        if not (self._pasta_dados / "estado.json").exists():
            self._salvar_json("estado.json", ESTADO_PADRAO.copy())
        if not (self._pasta_dados / "indice.json").exists():
            self._salvar_json("indice.json", {})
        if not (self._pasta_dados / "grafo.json").exists():
            self._salvar_json("grafo.json", {"nos": [], "arestas": []})
        if not (self._pasta_dados / "modulos.json").exists():
            self._salvar_json("modulos.json", {})

        self._sincronizar_changelog()

    def _garantir_pasta_nucleo(self):
        """Alias temporário para integrações antigas da IDE."""
        self._garantir_pasta_sac()

    def _migrar_dados_legados(self):
        """Copia dados da localização antiga sem apagar nem sobrescrever nada."""
        if not self._projeto_path or not self._pasta_sac:
            return

        legado = self._projeto_path / ".hen" / "nucleo"
        marcador = self._pasta_dados / ".migracao_hen_para_hen_concluida"
        if not legado.exists() or marcador.exists():
            return

        def _ignorar_segredos(_diretorio: str, nomes: list[str]) -> set[str]:
            proibidos = {
                ".env", ".env.local", ".env.production", ".env.development",
                "credentials.json", "secrets.json", "ias_provedores.json",
                "provedores.json", "config.json", "settings.json", ".ssh",
                "id_rsa", "id_ed25519",
            }
            return {
                nome for nome in nomes
                if nome.lower() in proibidos
                or "secret" in nome.lower()
                or "credential" in nome.lower()
                or "token" in nome.lower()
                or "key" in nome.lower()
                or nome.lower().endswith(
                    (".pem", ".key", ".p12", ".pfx", ".token", ".crt", ".cer", ".der")
                )
            }

        def _copiar_sem_sobrescrever(origem: str, destino: str):
            if Path(destino).exists():
                return destino
            return shutil.copy2(origem, destino)

        try:
            shutil.copytree(
                legado,
                self._pasta_sac,
                dirs_exist_ok=True,
                ignore=_ignorar_segredos,
                copy_function=_copiar_sem_sobrescrever,
            )
            notas_antigas = self._pasta_sac / "NOTAS.hen"
            notas_novas = self._pasta_sac / "NOTAS.hen"
            if notas_antigas.exists() and not notas_novas.exists():
                shutil.copy2(notas_antigas, notas_novas)
            marcador.parent.mkdir(parents=True, exist_ok=True)
            marcador.write_text(
                "Dados copiados de .hen/nucleo para .hen/sac sem sobrescrita.\n",
                encoding="utf-8",
            )
            log.ok("sac_conhecimento.py", "_migrar_dados_legados",
                   "dados antigos copiados para .hen/sac")
        except Exception as exc:
            log.erro("sac_conhecimento.py", "_migrar_dados_legados",
                     f"falha ao copiar dados antigos: {exc}")

    def _sincronizar_changelog(self):
        """
        Lê CHANGELOG.md do projeto e adiciona ao historico.md apenas entradas novas.
        Acumulativo — nunca apaga o que já está no histórico.
        Se o CHANGELOG não existir ou for apagado: nenhum efeito.
         Chamado automaticamente por _garantir_pasta_sac() (Analisar projeto).
        """
        if not self._projeto_path or not self._pasta_dados:
            return

        cl_path = self._projeto_path / "CHANGELOG.md"
        if not cl_path.exists():
            return

        try:
            cl_txt    = cl_path.read_text(encoding="utf-8")
            hist_path = self._pasta_dados / "historico.md"
            hist_txt  = hist_path.read_text(encoding="utf-8") if hist_path.exists() else ""

            # Extrai blocos do CHANGELOG — cada bloco começa com "## "
            blocos: list[str] = []
            atual:  list[str] = []
            for linha in cl_txt.splitlines():
                if linha.startswith("## "):
                    if atual:
                        blocos.append("\n".join(atual))
                    atual = [linha]
                elif atual:
                    atual.append(linha)
            if atual:
                blocos.append("\n".join(atual))

            # Filtra blocos cuja primeira linha ainda não está no histórico
            novas = [b for b in blocos if b.splitlines()[0].strip() not in hist_txt]

            if not novas:
                return

            # Adiciona em ordem cronológica (CHANGELOG é prepend = mais novo primeiro)
            agora    = datetime.now().strftime("%d/%m/%Y %H:%M")
            conteudo = f"\n\n## {agora} — sync CHANGELOG\n"
            conteudo += "\n\n".join(reversed(novas))

            with open(hist_path, "a", encoding="utf-8") as f:
                f.write(conteudo)

            log.ok("sac_conhecimento.py", "_sincronizar_changelog",
                   f"{len(novas)} entrada(s) nova(s) do CHANGELOG → historico.md")

        except Exception as e:
            log.aviso("sac_conhecimento.py", "_sincronizar_changelog", str(e))

    def _criar_se_nao_existe_em(self, pasta: Path, nome: str, conteudo: str):
        path = pasta / nome
        if not path.exists():
            path.write_text(conteudo, encoding="utf-8")

    # ── JSON interno ──────────────────────────────────────────────────────────

    def _salvar_json(self, nome: str, dados: dict):
        path = self._pasta_dados / nome
        path.parent.mkdir(parents=True, exist_ok=True)  # ← cria pasta se não existir
        path.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

    def _salvar_estado(self, estado: dict):
        self._salvar_json("estado.json", estado)

    def ler_estado(self) -> dict:
        if not self._pasta_sac:

            return ESTADO_PADRAO.copy()

        path = self._pasta_dados / "estado.json"
        if not path.exists():

            return ESTADO_PADRAO.copy()

        try:

            return json.loads(path.read_text(encoding="utf-8"))

        except Exception:

            return ESTADO_PADRAO.copy()

    def atualizar_estado(self, **kwargs):
        estado = self.ler_estado()
        estado.update(kwargs)
        self._salvar_estado(estado)

    def salvar_indice(self, indice: dict):
        if not self._pasta_sac:

            return

        self._garantir_pasta_sac()
        self._salvar_json("indice.json", indice)
        self.atualizar_estado(
            ultima_indexacao=datetime.now().isoformat(),
            arquivos_indexados=len(indice),
        )

    def salvar_grafo(self, grafo: dict):
        if not self._pasta_sac:

            return

        self._garantir_pasta_sac()
        self._salvar_json("grafo.json", grafo)

    def salvar_modulos(self, modulos: dict):
        if not self._pasta_sac:

            return

        self._garantir_pasta_sac()
        self._salvar_json("modulos.json", modulos)

    # ── Histórico (interno) ───────────────────────────────────────────────────

    # ⚠️  except genérico vazio
    def registrar_historico(self, evento: str):
        if not self._pasta_sac:

            return

        self._garantir_pasta_sac()
        path = self._pasta_dados / "historico.md"
        agora = datetime.now().strftime("%d/%m/%Y %H:%M")
        try:
            texto_atual = path.read_text(encoding="utf-8") if path.exists() else "# Histórico do Projeto\n"
            if "*Nenhum registro ainda.*" in texto_atual:
                texto_atual = "# Histórico do Projeto\n"
            nova_linha = f"\n## {agora}\n{evento}\n"
            path.write_text(texto_atual + nova_linha, encoding="utf-8")
        except Exception:
            pass

    # ── Documentos (.hen/sac/) ───────────────────────────────────────────────────

    def salvar_alertas(self, conteudo: str):
        if not self._pasta_sac:

            return

        self._garantir_pasta_sac()
        path = self._pasta_dados / "alertas.md"
        path.write_text(conteudo, encoding="utf-8")
        self.atualizar_estado(ultima_analise=datetime.now().isoformat())

    # ⚠️  função grande (116 linhas) | except genérico vazio
    def gerar_readme(self, indice: dict | None = None) -> bool:
        """
        Gera .hen/sac/README.md — cartão de visita do projeto para o GitHub.
        Lê PROJETO.md já gerado e _DOC_*.txt de cada pasta.
        NÃO toca o README.md da raiz do projeto.
        """
        if not self._pasta_sac or not self._projeto_path:

            return False

        self._garantir_pasta_sac()

        raiz  = self._projeto_path
        nome  = raiz.name
        agora = datetime.now().strftime("%d/%m/%Y %H:%M")

        # ── 1. Descrição — extrai do PROJETO.md já gerado ───────────────────────
        descricao = ""
        projeto_md = self._pasta_sac / "PROJETO.md"
        if projeto_md.exists():
            linhas_proj = projeto_md.read_text(encoding="utf-8").splitlines()
            # pula título (# NomeProjeto) e pega o primeiro parágrafo real
            for linha in linhas_proj[1:]:
                linha = linha.strip()
                if linha and not linha.startswith("#") and not linha.startswith("---") and not linha.startswith("*"):
                    descricao = linha
                    break

        # ── 2. Tecnologias — imports externos do indice.json ────────────────────
        idx = indice or {}
        if not idx and self._pasta_dados:
            idx_path = self._pasta_dados / "indice.json"
            if idx_path.exists():
                try:
                    idx = json.loads(idx_path.read_text(encoding="utf-8"))
                except Exception:
                    pass

        ignorar_stdlib = {
            "os", "sys", "re", "json", "math", "time", "pathlib", "typing",
            "datetime", "collections", "functools", "itertools", "threading",
            "subprocess", "logging", "io", "copy", "enum", "abc", "dataclasses",
            "contextlib", "traceback", "warnings", "string", "random", "uuid",
        }
        tecnologias: dict[str, int] = {}
        for arq_dados in idx.values():
            for imp in arq_dados.get("imports", []):
                if imp not in ignorar_stdlib and not imp.startswith("_"):
                    tecnologias[imp] = tecnologias.get(imp, 0) + 1

        tec_ordenadas = sorted(tecnologias, key=lambda k: -tecnologias[k])[:10]

        # ── 3. Estrutura — pastas com descrição do _DOC_*.txt ───────────────────
        estrutura_linhas = []
        try:
            pastas = sorted(
                p for p in raiz.iterdir()
                if p.is_dir() and not p.name.startswith(".")
                and p.name not in {"__pycache__", "venv", ".venv", "node_modules"}
            )
            for pasta in pastas:
                doc_path = pasta / f"_DOC_{pasta.name}.txt"
                if doc_path.exists():
                    txt = doc_path.read_text(encoding="utf-8").strip()
                    # pega só a primeira frase da descrição
                    primeira_frase = txt.split(".")[0].strip() if txt else ""
                    if primeira_frase:
                        estrutura_linhas.append(f"- `{pasta.name}/` — {primeira_frase}.")
                else:
                    estrutura_linhas.append(f"- `{pasta.name}/`")
        except Exception:
            pass

        # ── 4. Como rodar — detecta entry points ────────────────────────────────
        como_rodar = ""
        if (raiz / "requirements.txt").exists():
            como_rodar += "```bash\npip install -r requirements.txt\n```\n"
        elif (raiz / "pyproject.toml").exists():
            como_rodar += "```bash\npip install .\n```\n"
        for entry in ("main.py", "app.py", "run.py"):
            if (raiz / entry).exists():
                como_rodar += f"```bash\npython {entry}\n```\n"
                break

        # ── Monta o README ───────────────────────────────────────────────────────
        md = f"# {nome}\n\n"

        if descricao:
            md += f"{descricao}\n\n"

        if tec_ordenadas:
            md += f"## Tecnologias\n{', '.join(tec_ordenadas)}\n\n"

        if estrutura_linhas:
            md += "## Estrutura\n"
            md += "\n".join(estrutura_linhas) + "\n\n"

        if como_rodar:
            md += f"## Como rodar\n{como_rodar}\n"

        md += (
            "## Documentação\n"
            "- [`PROJETO.md`](PROJETO.md) — visão geral técnica e documentação por módulo\n"
            "- [`arquitetura.md`](_dados_/arquitetura.md) — estrutura de módulos e dependências\n"
            "- [`alertas.md`](_dados_/alertas.md) — problemas detectados automaticamente\n\n"
            f"---\n*Gerado pelo SAC — hen IDE em {agora}*\n"
        )

        try:
            (self._pasta_sac / "README.md").write_text(md, encoding="utf-8")

            return True

        except Exception:

            return False

    # ── Árvore (helper interno) ───────────────────────────────────────────────

    # ⚠️  função grande (53 linhas)
    def _arvore_str(self, indice: dict) -> list[str]:
        """
        Constrói a representação em árvore do projeto.
        Retorna lista de linhas (sem cabeçalho de seção).
        """
        if not self._projeto_path:

            return []

        raiz         = self._projeto_path
        nome_projeto = raiz.name
        ignorar      = _pastas_ignorar()

        linhas = ["```", f"📂 {nome_projeto}"]

        def _rec(diretorio: Path, prefixo: str = ""):
            try:
                itens = sorted(diretorio.iterdir(), key=lambda p: (p.is_file(), p.name))
            except PermissionError:

                return

            itens = [i for i in itens if i.name not in ignorar and not i.name.startswith(".")]
            for idx, item in enumerate(itens):
                ultimo    = idx == len(itens) - 1
                conector  = "└── " if ultimo else "├── "
                novo_pref = prefixo + ("    " if ultimo else "│   ")

                if item.is_dir():
                    linhas.append(f"{prefixo}{conector}{item.name}/")
                    _rec(item, novo_pref)
                else:
                    if item.suffix == ".py":
                        rel       = str(item.relative_to(raiz)).replace("\\", "/")
                        arq_dados = indice.get(rel) or indice.get(str(item.relative_to(raiz)))
                        if arq_dados:
                            fns   = len(arq_dados.get("funcoes", []))
                            cls   = len(arq_dados.get("classes", []))
                            lns   = arq_dados.get("linhas", 0)
                            extra = f"  ({lns}L"
                            if fns:
                                extra += f" · {fns}fn"
                            if cls:
                                extra += f" · {cls}cls"
                            extra += ")"
                            linhas.append(f"{prefixo}{conector}{item.name}{extra}")
                            continue
                    linhas.append(f"{prefixo}{conector}{item.name}")

        _rec(raiz)
        linhas.append("```")

        return linhas

    # ⚠️  função grande (107 linhas)
    def gerar_arquitetura(self, indice: dict, modulos: dict) -> bool:
        """
        Gera .hen/sac/_dados_/arquitetura.md com módulos, dependências e árvore do projeto.
        A árvore estava antes em arvore.md — agora está consolidada aqui.
        """
        if not self._pasta_sac:

            return False

        self._garantir_pasta_sac()

        agora  = datetime.now().strftime("%d/%m/%Y %H:%M")
        linhas = [
            "# Arquitetura do Projeto",
            f"\n*Gerado automaticamente pelo SAC — {agora}*\n",
        ]

        # ── Módulos ──────────────────────────────────────────────────────────
        linhas.append("## Módulos\n")
        for pasta, dados in sorted(modulos.items()):
            if not isinstance(dados, dict):
                continue
            arqs  = dados.get("arquivos", 0)
            fns   = dados.get("funcoes",  0)
            cls_  = dados.get("classes",  0)
            lns   = dados.get("linhas",   0)
            nome_mod = pasta if pasta != "." else "(raiz)"
            linhas.append(f"### {nome_mod}  ({arqs} arq · {fns} fn · {cls_} cls · {lns} linhas)\n")

            for arq_id, arq_dados in sorted(indice.items()):
                pasta_arq = str(Path(arq_id).parent)
                if pasta_arq == "." and pasta == ".":
                    pass
                elif pasta_arq != pasta:
                    continue

                nome_arq = Path(arq_id).name
                fns_arq  = arq_dados.get("funcoes", [])
                cls_arq  = arq_dados.get("classes", [])
                lns_arq  = arq_dados.get("linhas",  0)

                partes_arq = []
                if fns_arq:
                    nomes_fn = ", ".join(f["nome"] for f in fns_arq)
                    partes_arq.append(f"fn: {nomes_fn}")
                if cls_arq:
                    nomes_cls = ", ".join(c["nome"] for c in cls_arq)
                    partes_arq.append(f"cls: {nomes_cls}")

                detalhe = f" — {'; '.join(partes_arq)}" if partes_arq else ""
                linhas.append(f"- `{nome_arq}` ({lns_arq}L){detalhe}")

            linhas.append("")

        # ── Mapa de dependências ──────────────────────────────────────────────
        linhas.append("## Mapa de Dependências\n")
        linhas.append("| Arquivo | Importa |")
        linhas.append("|---------|---------|")

        for arq_id, arq_dados in sorted(indice.items()):
            imports = arq_dados.get("imports", [])
            if imports:
                nome_arq = Path(arq_id).name
                linhas.append(f"| `{nome_arq}` | {', '.join(imports)} |")

        linhas.append("")

        # ── Circulares ────────────────────────────────────────────────────────
        circulares = self._detectar_circulares(indice)
        if circulares:
            linhas.append("## ⚠️ Dependências Circulares\n")
            for par in circulares:
                linhas.append(f"- `{par[0]}` ↔ `{par[1]}`")
            linhas.append("")

        # ── Árvore (incorporada — antes era arvore.md) ────────────────────────
        agora_arvore = datetime.now().strftime("%d/%m/%Y %H:%M")
        linhas.append("## Árvore do Projeto\n")
        linhas.extend(self._arvore_str(indice))
        linhas.append("")

        # Resumo por pasta
        if indice:
            linhas.append("### Resumo por pasta\n")
            pastas: dict[str, dict] = {}
            for arq_id, dados in indice.items():
                pasta = str(Path(arq_id).parent).replace("\\", "/")
                if pasta not in pastas:
                    pastas[pasta] = {"arquivos": 0, "funcoes": 0, "classes": 0, "linhas": 0}
                pastas[pasta]["arquivos"] += 1
                pastas[pasta]["funcoes"]  += len(dados.get("funcoes", []))
                pastas[pasta]["classes"]  += len(dados.get("classes", []))
                pastas[pasta]["linhas"]   += dados.get("linhas", 0)

            linhas.append("| Pasta | Arquivos | Funções | Classes | Linhas |")
            linhas.append("|-------|----------|---------|---------|--------|")
            for pasta, d in sorted(pastas.items()):
                nome_p = pasta if pasta != "." else "(raiz)"
                linhas.append(f"| `{nome_p}` | {d['arquivos']} | {d['funcoes']} | {d['classes']} | {d['linhas']} |")
            linhas.append("")

        try:
            (self._pasta_dados / "arquitetura.md").write_text("\n".join(linhas), encoding="utf-8")

            return True

        except Exception:

            return False

    def gerar_arvore(self, indice: dict) -> bool:
        """
        Descontinuado — a árvore agora está consolidada em arquitetura.md.
        Mantido para não quebrar chamadas existentes.
        """

        return True

    def _detectar_circulares(self, indice: dict) -> list[tuple]:
        """Detecta pares de arquivos com dependência circular."""
        base_map: dict[str, str] = {}
        for arq_id in indice:
            base = Path(arq_id).stem
            base_map[base] = arq_id

        circulares = set()
        for arq_id, dados in indice.items():
            nome_base = Path(arq_id).stem
            for imp in dados.get("imports", []):
                imp_id = base_map.get(imp)
                if not imp_id:
                    continue
                imp_dados = indice.get(imp_id, {})
                if nome_base in imp_dados.get("imports", []):
                    par = tuple(sorted([Path(arq_id).name, Path(imp_id).name]))
                    circulares.add(par)

        return list(circulares)

    # ── System prompt ─────────────────────────────────────────────────────────

    def para_system_prompt(self) -> str:
        """Retorna contexto completo do projeto para injetar no system prompt da IA."""
        if not self._pasta_sac or not self._pasta_sac.exists():

            return ""

        partes = []

        pm = self._pasta_sac / "projeto.md"
        if pm.exists():
            txt = pm.read_text(encoding="utf-8").strip()
            if txt and "Descreva aqui" not in txt and len(txt) > 80:
                partes.append(f"=== PROJETO.MD (editado pelo usuário) ===\n{txt}")

        dm = self._pasta_sac / "decisoes.md"
        if dm.exists():
            txt = dm.read_text(encoding="utf-8").strip()
            if txt and "Registre aqui" not in txt and len(txt) > 120:
                partes.append(f"=== DECISÕES DO PROJETO ===\n{txt}")

        for nome_notas in ("NOTAS.txt", "NOTAS.hen", "NOTAS.hen"):
            nt = self._pasta_sac / nome_notas
            if not nt.exists():
                continue
            txt = nt.read_text(encoding="utf-8").strip()
            # Evita inserir o template vazio no contexto da IA.
            if txt and "Diário do projeto" not in txt and len(txt) > 30:
                partes.append(f"=== NOTAS DO USUÁRIO ===\n{txt}")
                break

        # _DOC_PERFORMANCE.txt — histórico de bugs de thread, freezes e otimizações
        dp = self._pasta_sac / "_DOC_PERFORMANCE.txt"
        if dp.exists():
            txt = dp.read_text(encoding="utf-8").strip()
            if txt and "LOG DE PERFORMANCE" in txt and len(txt) > 100:
                # injeta só as últimas 30 linhas para não inflar o prompt
                todas = txt.splitlines()
                partes.append(
                    "=== PERFORMANCE DO PROJETO (últimas entradas) ===\n"
                    + "\n".join(todas[-30:])
                )

        am = self._pasta_dados / "alertas.md" if self._pasta_dados else None
        if am and am.exists():
            txt = am.read_text(encoding="utf-8").strip()
            if txt and "Nenhum alerta" not in txt:
                partes.append(f"=== ALERTAS DO SAC ===\n{txt}")

        hm = self._pasta_dados / "historico.md"
        if hm.exists():
            txt = hm.read_text(encoding="utf-8").strip()
            if txt and "Nenhum registro" not in txt:
                todas = txt.splitlines()
                partes.append("=== HISTÓRICO (últimas entradas) ===\n" + "\n".join(todas[-20:]))

        estado = self.ler_estado()
        if estado.get("arquivos_indexados"):
            partes.append(
                f"=== ESTADO DO SAC ===\n"
                f"Arquivos indexados: {estado['arquivos_indexados']}\n"
                f"Última indexação: {estado.get('ultima_indexacao', 'nunca')}\n"
                f"Última análise: {estado.get('ultima_analise', 'nunca')}"
            )

        return "\n\n".join(partes)
