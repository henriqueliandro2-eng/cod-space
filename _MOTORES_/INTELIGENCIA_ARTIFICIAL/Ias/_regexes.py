# 📁 _PAINEL_DIREITO_/Ias/_regexes.py
"""
Expressões regulares, constantes e helpers puros compartilhados entre
painel_ia.py, _HandlersMixin (ias_handlers.py) e _OrquestradorMixin
(ias_orquestrador.py).

Centralizar aqui elimina duplicação e evita o import circular que surgiria
se os mixins importassem diretamente de painel_ia.py.
"""
import os
import re


_RE_REFERENCIA_PAGINA_WEB = re.compile(
    r"\b(?:p[aá]gina|site|aba|navegador|browser|url|p[aá]gina web)\b",
    re.IGNORECASE,
)
_RE_PEDIDO_LEITURA_WEB = re.compile(
    r"\b(?:ler|leia|leitura|ver|veja|olha|olhe|analisa|analise|"
    r"resuma|resume|resumir|explique|descreva|detalha|identifica|"
    r"consegue|d[aá] conta|o que|que tipo|qual)\b",
    re.IGNORECASE,
)


def mensagem_pede_contexto_web(texto: str) -> bool:
    """Detecta quando a mensagem pede explicitamente leitura da página aberta."""
    texto = str(texto or "")
    return bool(
        _RE_REFERENCIA_PAGINA_WEB.search(texto)
        and _RE_PEDIDO_LEITURA_WEB.search(texto)
    )


# ── Linguagens de shell — nunca salvar como arquivo (WinError 123) ───────────
_SHELLS_IA = frozenset({
    "sh", "bash", "shell", "zsh", "fish", "cmd",
    "batch", "bat", "console", "terminal",
    "ps1", "powershell", "dos",
})

# ── VER: token de leitura inline ─────────────────────────────────────────────
_RE_VER = re.compile(r"\[VER:\s*(.+?)\]", re.IGNORECASE)

# ── Arquivo gerado com # 📁 ───────────────────────────────────────────────────
_RE_ARQUIVO_GERADO = re.compile(
    r"```(\w*)\n"
    r"(?:#[^\S\n]*(?:📁[^\S\n]*))?"
    r"([^\n]+\.\w+)\n"
    r"([\s\S]*?)"
    r"```",
    re.MULTILINE,
)

# ── Placeholder / código omitido ──────────────────────────────────────────────
_RE_PLACEHOLDER = re.compile(
    r"#\s*\[.*?(método|metodo|restante|continuação|continuacao|implementa"
    r"|código|codigo|igual|resto|todo|aqui|omitido|anterior|same).*?\]"
    r"|#\s*\.{2,}"
    r"|#\s*(resto|restante|continuação|continuacao).*?(igual|omitido)"
    r"|#\s*\.\.\.\s*$"
    r"|\.\.\.\s*#\s*(resto|igual|código|codigo|omitido)"
    r"|#\s*\[resto\s+do\s+c[oó]digo\]"
    r"|#\s*mantém?\s+o\s+resto"
    r"|#\s*idem\s+anterior",
    re.IGNORECASE | re.MULTILINE,
)

# ── Nomes de arquivo mencionados no chat ─────────────────────────────────────
_RE_ARQUIVO_MENCIONADO = re.compile(
    r"\b([\w][\w._/\\-]*\.(?:py|txt|json|md|yaml|yml|toml|ini|cfg))\b",
    re.IGNORECASE,
)

# ── HEN-PATCH (edição cirúrgica no editor aberto) ───────────────────────────
_RE_CIRURGICO = re.compile(
    r"HEN-PATCH:\s*([^\n]+\.py)\s*\r?\n"
    r"ANTES:\s*\r?\n```[^\r\n]*\r?\n(.*?)\r?\n```\s*\r?\n"
    r"DEPOIS:\s*\r?\n```[^\r\n]*\r?\n(.*?)\r?\n```",
    re.DOTALL | re.IGNORECASE,
)

# ── HEN-PIP ─────────────────────────────────────────────────────────────────
_RE_HEN_PIP = re.compile(r"HEN-PIP:\s*([^\r\n]+)", re.IGNORECASE)

# ── HEN-RUN (execução autônoma — shell genérico) ────────────────────────────
# O protocolo pode aparecer dentro de uma lista/markdown. A remoção de
# delimitadores finais é feita pelo handler, pois `]` também pode ser um
# caractere legítimo dentro de aspas no comando.
_RE_HEN_RUN  = re.compile(r"HEN-RUN:\s*([^\r\n]+)", re.IGNORECASE)

# ── HEN-PWSH (PowerShell — scripts de servidor/automação) ───────────────────
_RE_HEN_PWSH = re.compile(r"HEN-PWSH:\s*([^\r\n]+)", re.IGNORECASE)

# ── HEN-DEL (deleção com confirmação) ───────────────────────────────────────
_RE_HEN_DEL = re.compile(r"HEN-DEL:\s*([^\r\n]+)", re.IGNORECASE)

# ── HEN-GIT ─────────────────────────────────────────────────────────────────
_RE_HEN_GIT = re.compile(r"HEN-GIT:\s*([^\r\n]+)", re.IGNORECASE)

# ── Ferramentas autônomas ─────────────────────────────────────────────────────
_RE_FERR_CRIAR = re.compile(
    r"HEN-CRIAR:\s*(.+?)\n<<<CONTEUDO>>>\n(.*?)<<<FIM>>>",
    re.DOTALL,
)
_RE_FERR_DELETAR = re.compile(r"HEN-DELETAR:\s*([^\r\n]+)", re.IGNORECASE)
_RE_FERR_LER     = re.compile(r"HEN-LER:\s*([^\r\n]+)",     re.IGNORECASE)
_RE_FERR_LISTAR  = re.compile(r"HEN-LISTAR:\s*([^\r\n]+)",  re.IGNORECASE)
_RE_FERR_EDITAR  = re.compile(
    r"HEN-EDITAR:\s*(.+?)\n<<<DE>>>\n(.*?)<<<PARA>>>\n(.*?)<<<FIM>>>",
    re.DOTALL,
)

# ── HEN-EXEC (execução em lote com sandbox Python) ──────────────────────────
_RE_HEN_EXEC = re.compile(
    r"HEN-EXEC\s*\r?\n<<<SCRIPT>>>\r?\n(.*?)<<<FIM>>>",
    re.DOTALL,
)

# ── pip install mencionado em texto livre ─────────────────────────────────────
_RE_PIP_MENTION = re.compile(r"pip\s+install\s+([\w\-\.]+)", re.IGNORECASE)

# ── Caminho raiz da IDE (3 níveis acima deste arquivo) ───────────────────────
_IDE_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)


# ── N-01: heurística para identificar perguntas simples ──────────────────────
_CODIGO_COMPLEXO = (
    "`", "def ", "class ", "import ", "async ", "await ",
    "função", "funcao", "implementa", "implemente",
    "refatora", "refatorar", "refatore",
    "cria ", "crie ", "criar ",
    "gera ", "gere ", "gerar ",
    "adiciona ", "adicione ", "adicionar ",
)

_ESCOPO_AMPLO = (
    "módulo inteiro", "modulo inteiro",
    "projeto inteiro", "projeto todo",
    "toda a base", "base inteira",
    "todos os arquivos", "todas as pastas",
    "em todo o projeto", "no projeto inteiro",
    "alteração em massa", "alteracoes em massa",
    "alteração global", "alteracao global",
)

_ACOES_DESTRUTIVAS = (
    "deleta", "delete", "deletar",
    "apaga", "apague", "apagar",
    "remove", "remova", "remover",
    "git restore", "git reset", "git clean",
    "faz commit", "fazer commit", "commit ",
    "git push", "git pull",
)

_MULTIPLAS_ETAPAS = (
    "depois", "em seguida", "após", "apos",
    "por fim", "passo a passo", "etapas",
    "e também", "e tambem", "além disso", "alem disso",
)

_ACOES_COMPLEXAS = (
    "migra", "migre", "migrar",
    "reorganiza", "reorganize", "reorganizar",
    "reestrutura", "reestruture", "reestruturar",
    "desacopla", "desacople", "desacoplar",
    "integra", "integre", "integrar",
    "otimiza", "otimize", "otimizar",
    "crie testes", "criar testes",
    "atualiza os testes", "atualizar os testes",
    "executa os testes", "executar os testes",
)


def _eh_pergunta_simples(texto: str) -> bool:
    """
    Retorna True se a mensagem é simples o suficiente para pular
    Planejador e Crítico — economiza latência em perguntas diretas.

    Critérios:
      • não vazia
      • sem código ou palavras-chave de implementação
      • sem menção a múltiplos arquivos
      • sem escopo amplo ou múltiplas etapas
      • sem ação destrutiva ou tarefa estrutural

    O tamanho da mensagem não decide mais sozinho. Uma explicação longa
    e simples pode pular o Planejador; uma solicitação curta e complexa
    continua ativando a análise.
    """
    if not texto or not texto.strip():
        return False

    t = texto.lower()
    if any(k in t for k in _CODIGO_COMPLEXO):
        return False

    arquivos = {
        caminho.lower()
        for caminho in _RE_ARQUIVO_MENCIONADO.findall(texto)
    }
    if len(arquivos) >= 2:
        return False

    if any(k in t for k in _ESCOPO_AMPLO):
        return False

    if any(k in t for k in _ACOES_DESTRUTIVAS):
        return False

    if any(k in t for k in _MULTIPLAS_ETAPAS):
        return False

    if any(k in t for k in _ACOES_COMPLEXAS):
        return False

    return True
