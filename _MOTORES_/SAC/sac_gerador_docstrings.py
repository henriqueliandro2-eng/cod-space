# _MOTORES_/SAC/sac_gerador_docstrings.py
"""
Gera docstrings Google em português para funções e classes sem documentação.

IA: centralizada em sac_ia.chamar_ia().
    Prioridade: IA do computador (Ollama) → IA da rede (OpenRouter) → None.
Chamado pelo painel_projeto.py via GerarDocstringsThread.
"""

import ast
import re
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QThread
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from LOG_.log import log
from .sac_ia import chamar_ia
_ARQ = "sac_gerador_docstrings.py"

# ══════════════════════════════════════════════════════════════════════════════
# Configuração via SAC; nomes antigos continuam aceitos pela IDE.
# ══════════════════════════════════════════════════════════════════════════════

def _pastas_ignorar() -> set[str]:
    try:
        from .configuracao import sac_config_global
        cfg = sac_config_global()
        fixas  = set(cfg.obter("formatar", "pastas_fixas_ignorar", [
            ".venv", ".git", "__pycache__", "venv", "node_modules",
            ".mypy_cache", ".pytest_cache", ".nucleo", ".hen", ".hen",
        ]))
        extras = set(cfg.obter("formatar", "pastas_ignorar", []))

        return fixas | extras

    except Exception:

        return {"__pycache__", ".git", ".hen", ".hen", ".nucleo", "venv", ".venv", "node_modules"}

def _arquivos_ignorar() -> set[str]:
    try:
        from .configuracao import sac_config_global
        cfg = sac_config_global()

        return set(cfg.obter("formatar", "arquivos_ignorar", []))

    except Exception:

        return set()

def _system_prompt_docstrings() -> str:
    try:
        from .configuracao import sac_config_global
        cfg = sac_config_global()

        return cfg.obter(

            "documentador",
            "system_prompt_docstrings",
            "Você é um assistente técnico que escreve docstrings Google em português "
            "para código Python. Responda APENAS com a docstring, sem código extra, "
            "sem blocos de markdown, sem explicações.",
        )
    except Exception:

        return (

            "Você é um assistente técnico que escreve docstrings Google em português "
            "para código Python. Responda APENAS com a docstring, sem código extra, "
            "sem blocos de markdown, sem explicações."
        )

def _ia_configurada(host=None) -> bool:
    """Consulta provedores de IA apenas pelo contrato opcional do núcleo."""
    if host is None:
        return False
    from _NUCLEO_.contratos import CapabilityUnavailable
    provedores = host.obter_provedores_ia()
    return not isinstance(provedores, CapabilityUnavailable)

# ══════════════════════════════════════════════════════════════════════════════
# AST — detecta e insere docstrings
# ══════════════════════════════════════════════════════════════════════════════

def _tem_docstring(node: ast.FunctionDef | ast.ClassDef) -> bool:
    if not node.body:

        return False

    primeiro = node.body[0]

    return (

        isinstance(primeiro, ast.Expr)
        and isinstance(primeiro.value, ast.Constant)
        and isinstance(primeiro.value.value, str)
    )

def _assinatura(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = []
    for arg in node.args.args:
        args.append(arg.arg)
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    for arg in node.args.kwonlyargs:
        args.append(arg.arg)
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")

    return f"def {node.name}({', '.join(args)})"

def _montar_prompt(node, tipo: str, contexto_classe: str = "") -> str:
    """Monta o prompt para a IA. Usa obter_prompt() para permitir customização."""
    from .sac_ia import obter_prompt

    if tipo == "funcao":
        # _assinatura só funciona para FunctionDef/AsyncFunctionDef (têm .args)
        sig = _assinatura(node)
        ctx = f" (dentro da classe `{contexto_classe}`)" if contexto_classe else ""
        template = obter_prompt("docstring", "funcao")
        if template:
            codigo = f"def {node.name}(...){ctx}\n{sig}"
            return template.format(codigo=codigo)
        # fallback se template vazio
        return (
            f"Função Python{ctx}:\n```python\n{sig}\n```\n\n"
            "Escreva uma docstring Google em português para esta função. "
            "Inclua Args e Returns apenas se relevante. "
            "Máximo 4 linhas. Sem blocos de código, só o texto da docstring."
        )
    else:
        template = obter_prompt("docstring", "classe")
        if template:
            return template.format(codigo=f"class {node.name}")
        # fallback se template vazio
        return (
            f"Classe Python: `{node.name}`\n\n"
            "Escreva uma docstring Google em português descrevendo esta classe. "
            "Máximo 3 linhas. Sem blocos de código, só o texto da docstring."
        )

def _limpar_docstring(texto: str) -> str:
    """Extrai o conteudo da docstring mesmo que a IA devolva class/def."""
    texto = texto.strip()
    texto = re.sub(r"^```[a-z]*\n?", "", texto)
    texto = re.sub(r"\n?```$", "", texto)
    texto = texto.strip()
    # Se a IA devolveu class/def com docstring dentro, extrai so o conteudo
    achou = re.search('\"\"\"(.*?)\"\"\"', texto, re.DOTALL)
    if achou:

        return achou.group(1).strip()

    # Remove aspas triplas soltas
    texto = re.sub('^\"\"\"\n?', "", texto)
    texto = re.sub('\n?\"\"\"$', "", texto)

    return texto.strip()

def _inserir_docstring_em_arquivo(path: Path, *, host=None) -> int:
    try:
        source = path.read_text(encoding="utf-8")
        tree   = ast.parse(source)
    except Exception:

        return 0

    linhas    = source.splitlines(keepends=True)
    inseridos = 0
    nos: list[tuple[int, str, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if not _tem_docstring(node):
                nos.append((node.lineno, "classe", ""))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not _tem_docstring(item):
                        nos.append((item.lineno, "funcao", node.name))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not _tem_docstring(node):
                nos.append((node.lineno, "funcao", ""))

    if not nos:

        return 0

    nos_unicos = list({n[0]: n for n in nos}.values())
    nos_unicos.sort(key=lambda x: x[0], reverse=True)

    tree = ast.parse(source)
    mapa: dict[int, ast.AST] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            mapa[node.lineno] = node

    sys_prompt = _system_prompt_docstrings()

    for lineno, tipo, ctx_classe in nos_unicos:
        node = mapa.get(lineno)
        if not node:
            continue

        prompt   = _montar_prompt(node, tipo, ctx_classe)
        resposta = chamar_ia(
            prompt, max_tokens=300, system_prompt=sys_prompt, host=host
        )
        if not resposta:
            continue

        doc = _limpar_docstring(resposta)
        if not doc:
            continue

        idx_corpo = node.body[0].lineno - 1
        indent    = re.match(r"^(\s*)", linhas[idx_corpo]).group(1)

        if "\n" in doc:
            linhas_doc    = doc.splitlines()
            doc_formatada = (
                f'{indent}"""\n'
                + "\n".join(f"{indent}{l}" for l in linhas_doc)
                + f'\n{indent}"""\n'
            )
        else:
            doc_formatada = f'{indent}"""{doc}"""\n'

        linhas.insert(idx_corpo, doc_formatada)
        inseridos += 1
        log.ok(
            _ARQ, "_inserir_docstring_em_arquivo",
            f"✅ Docstring inserida: {node.name} (linha {lineno})"
        )

    if inseridos:
        path.write_text("".join(linhas), encoding="utf-8")

    return inseridos

# ══════════════════════════════════════════════════════════════════════════════
# Gerador principal
# ══════════════════════════════════════════════════════════════════════════════

class GeradorDocstrings(QObject):
    progresso = Signal(str)
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def gerar(self):
        conhecimento = self._sac._conhecimento
        raiz: Path   = conhecimento.raiz

        if not raiz or not raiz.exists():
            msg = "Projeto não definido"
            log.erro(_ARQ, "gerar", msg)
            self.erro.emit(msg)

            return

        if not _ia_configurada(getattr(self._sac, "host", None)):
            msg = "Nenhum provedor de IA configurado — configure Ollama ou OpenRouter nas configurações"
            log.aviso(_ARQ, "gerar", msg)
            self.erro.emit(msg)

            return

        ignorar_pastas = _pastas_ignorar()
        ignorar_arqs   = _arquivos_ignorar()

        arquivos_py = [
            p for p in raiz.rglob("*.py")
            if not any(parte in ignorar_pastas for parte in p.parts)
            and p.name not in ignorar_arqs
        ]

        log.info(_ARQ, "gerar", f"{len(arquivos_py)} arquivos .py encontrados")
        total_inseridos = 0

        for arq in sorted(arquivos_py):
            rel = arq.relative_to(raiz)
            self.progresso.emit(f"Analisando {rel}...")
            n = _inserir_docstring_em_arquivo(
                arq, host=getattr(self._sac, "host", None)
            )
            if n:
                self.progresso.emit(f"  ✅ {n} docstring(s) em {rel.name}")
                total_inseridos += n

        msg = f"{total_inseridos} docstring(s) inserida(s) em {len(arquivos_py)} arquivo(s)"
        log.ok(_ARQ, "gerar", msg)
        self.concluido.emit(msg)

# ══════════════════════════════════════════════════════════════════════════════
# QThread wrapper
# ══════════════════════════════════════════════════════════════════════════════

class GerarDocstringsThread(_ThreadSegura):
    progresso = Signal(str)
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def run(self):
        gerador = GeradorDocstrings(self._sac)
        gerador.progresso.connect(self.progresso)
        gerador.concluido.connect(self.concluido)
        gerador.erro.connect(self.erro)
        gerador.gerar()
