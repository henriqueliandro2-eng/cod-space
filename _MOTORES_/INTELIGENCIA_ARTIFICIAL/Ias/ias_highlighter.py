# 📁 _PAINEL_DIREITO_/Ias/ias_highlighter.py
"""
Syntax highlighting básico para Python e JavaScript/TypeScript.
Usado pelo PainelGerados para colorir código gerado pela IA.
"""

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import (
    QColor, QFont, QSyntaxHighlighter, QTextCharFormat
)
from CONFIGURA_ import (
    IA_SINTAXE_KEYWORD, IA_SINTAXE_BUILTIN, IA_SINTAXE_STRING,
    IA_SINTAXE_COMMENT, IA_SINTAXE_NUMBER, IA_SINTAXE_DECORATOR,
    IA_SINTAXE_FUNC, IA_SINTAXE_CLASS, IA_SINTAXE_SELF, IA_SINTAXE_OPERATOR,
)

def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.Bold)
    if italic:
        fmt.setFontItalic(True)

    return fmt

# ── Paleta — controlada por _CONFIGURA_/__init__.py (seção 20)
_C = {
    "keyword":   _fmt(IA_SINTAXE_KEYWORD,   bold=True),
    "builtin":   _fmt(IA_SINTAXE_BUILTIN),
    "string":    _fmt(IA_SINTAXE_STRING),
    "comment":   _fmt(IA_SINTAXE_COMMENT,   italic=True),
    "number":    _fmt(IA_SINTAXE_NUMBER),
    "decorator": _fmt(IA_SINTAXE_DECORATOR),
    "func_def":  _fmt(IA_SINTAXE_FUNC,      bold=True),
    "class_def": _fmt(IA_SINTAXE_CLASS,     bold=True),
    "self":      _fmt(IA_SINTAXE_SELF),
    "operator":  _fmt(IA_SINTAXE_OPERATOR),
}

_KEYWORDS_PY = (
    "False|None|True|and|as|assert|async|await|break|class|continue|def|del|"
    "elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|"
    "not|or|pass|raise|return|try|while|with|yield"
)

_BUILTINS_PY = (
    "abs|all|any|bin|bool|bytes|callable|chr|dict|dir|divmod|enumerate|eval|"
    "exec|filter|float|format|frozenset|getattr|globals|hasattr|hash|help|hex|"
    "id|input|int|isinstance|issubclass|iter|len|list|locals|map|max|min|next|"
    "object|oct|open|ord|pow|print|property|range|repr|reversed|round|set|"
    "setattr|slice|sorted|staticmethod|str|sum|super|tuple|type|vars|zip"
)

_KEYWORDS_JS = (
    "break|case|catch|class|const|continue|debugger|default|delete|do|else|"
    "export|extends|finally|for|function|if|import|in|instanceof|let|new|"
    "return|static|super|switch|this|throw|try|typeof|var|void|while|with|yield|"
    "async|await|of|from|null|undefined|true|false"
)

class CodeHighlighter(QSyntaxHighlighter):
    """
    Highlighter que detecta a linguagem pelo primeiro token e aplica
    as regras correspondentes. Suporta Python, JS/TS e fallback genérico.
    """

    # 💡 language_opc = Literal["python"] ← defina os valores válidos
    def __init__(self, document, language: str = "python"):
        super().__init__(document)
        self._language = language.lower()
        self._rules: list[tuple[QRegularExpression, QTextCharFormat]] = []
        self._build_rules()

    def set_language(self, language: str):
        self._language = language.lower()
        self._rules = []
        self._build_rules()
        self.rehighlight()

    # ── Construção das regras ────────────────────────────────────────────────

    def _build_rules(self):
        lang = self._language

        if lang in ("python", "py"):
            self._build_python()
        elif lang in ("javascript", "js", "typescript", "ts", "jsx", "tsx"):
            self._build_js()
        else:
            # fallback: strings e comentários genéricos
            self._add(r'"[^"\\]*(?:\\.[^"\\]*)*"', _C["string"])
            self._add(r"'[^'\\]*(?:\\.[^'\\]*)*'", _C["string"])
            self._add(r"#[^\n]*",                  _C["comment"])
            self._add(r"//[^\n]*",                 _C["comment"])
            self._add(r"\b\d+\.?\d*\b",            _C["number"])

    def _build_python(self): # Decorators
        self._add(r"@\w+",                                    _C["decorator"])
        # def nome
        self._add(r"\bdef\s+(\w+)",                          _C["func_def"])
        # class Nome
        self._add(r"\bclass\s+(\w+)",                        _C["class_def"])
        # Keywords
        self._add(rf"\b({_KEYWORDS_PY})\b",                  _C["keyword"])
        # Builtins
        self._add(rf"\b({_BUILTINS_PY})\b",                  _C["builtin"])
        # self / cls
        self._add(r"\b(self|cls)\b",                          _C["self"])
        # f-strings, strings triplas e simples
        self._add(r'"""[\s\S]*?"""',                          _C["string"])
        self._add(r"'''[\s\S]*?'''",                          _C["string"])
        self._add(r'f?"[^"\\]*(?:\\.[^"\\]*)*"',              _C["string"])
        self._add(r"f?'[^'\\]*(?:\\.[^'\\]*)*'",              _C["string"])
        # Comentários
        self._add(r"#[^\n]*",                                 _C["comment"])
        # Números
        self._add(r"\b0x[0-9a-fA-F]+\b",                     _C["number"])
        self._add(r"\b\d+\.?\d*([eE][+-]?\d+)?\b",           _C["number"])

    def _build_js(self): # function nome / =>
        self._add(r"\bfunction\s+(\w+)",                      _C["func_def"])
        self._add(r"\b(\w+)\s*=\s*(?:async\s*)?\(",          _C["func_def"])
        # class Nome
        self._add(r"\bclass\s+(\w+)",                        _C["class_def"])
        # Keywords
        self._add(rf"\b({_KEYWORDS_JS})\b",                  _C["keyword"])
        # Template literals
        self._add(r"`[^`]*`",                                 _C["string"])
        # Strings
        self._add(r'"[^"\\]*(?:\\.[^"\\]*)*"',               _C["string"])
        self._add(r"'[^'\\]*(?:\\.[^'\\]*)*'",               _C["string"])
        # Comentários bloco e linha
        self._add(r"/\*[\s\S]*?\*/",                         _C["comment"])
        self._add(r"//[^\n]*",                               _C["comment"])
        # Números
        self._add(r"\b0x[0-9a-fA-F]+\b",                    _C["number"])
        self._add(r"\b\d+\.?\d*([eE][+-]?\d+)?\b",          _C["number"])

    def _add(self, pattern: str, fmt: QTextCharFormat):
        self._rules.append((QRegularExpression(pattern), fmt))

    # ── Highlight de cada bloco ──────────────────────────────────────────────

    def highlightBlock(self, text: str):
        for regex, fmt in self._rules:
            it = regex.globalMatch(text)
            while it.hasNext():
                m = it.next()
                # Se tem grupo de captura, destaca só o grupo 1; senão, o match todo
                if m.lastCapturedIndex() >= 1:
                    start  = m.capturedStart(1)
                    length = m.capturedLength(1)
                else:
                    start  = m.capturedStart()
                    length = m.capturedLength()
                self.setFormat(start, length, fmt)
