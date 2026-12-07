# 📁 _MOTORES_.TERMINAIS/terminal_powershell.py
"""
_MOTORES_.TERMINAIS/terminal_powershell.py
Terminal PowerShell com cores ANSI reais.
"""
from _MOTORES_.TRADUTOR import traduzir
import platform
import re, os
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QTextEdit, QToolTip, QPushButton, QLabel, QToolButton, QMenu, QLineEdit
import json, uuid, datetime, pathlib
from PySide6.QtCore import Qt, QTimer, Signal, QSize, QProcess
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from PySide6.QtGui import QFont, QTextCursor, QColor, QTextCharFormat, QDesktopServices
from CONFIGURA_.gerenciador_tema import tema_global
from _NUCLEO_.contratos import CapabilityUnavailable
IS_WINDOWS = platform.system() == "Windows"
# ── Regex: detecta linha de sucesso do pip ────────────────────────────────────
# Exemplo: "Successfully installed watchdog-3.0.0 requests-2.31.0"
_RE_PIP_OK = re.compile(
    r'Successfully installed\s+((?:[\w.\-]+ *)+)',
    re.IGNORECASE,
)
_RE_TRACEBACK = re.compile(r'(?:File|Arquivo) "(.+?)", (?:line|linha) (\d+)')
_RE_URL       = re.compile(r'https?://[^\s)"\'>]+')
_RE_CAMINHO   = re.compile(r'[A-Za-z]:[/\\][^\s"\'<>|*?\r\n]+')
# Detecta URLs de servidor local: http://127.0.0.1:PORT ou http://localhost:PORT
_RE_SERVIDOR  = re.compile(r'http://(?:127\.0\.0\.1|localhost|0\.0\.0\.0):(\d+)', re.IGNORECASE)

# ── Helpers de cor ────────────────────────────────────────────────────────────

# 💡 padrao_opc = Literal["#cccccc"] ← defina os valores válidos
def _cor(tema: dict, *chaves, padrao: str = "#cccccc") -> str:
    atual = tema
    for chave in chaves:
        if not isinstance(atual, dict) or chave not in atual:

            return padrao

        atual = atual[chave]
    if isinstance(atual, str) and len(atual) == 9:

        return atual[:7]

    return atual if isinstance(atual, str) else padrao


def _qobject_valido(objeto) -> bool:
    if objeto is None:
        return False
    try:
        import shiboken6
    except ImportError:
        return True
    try:
        return bool(shiboken6.isValid(objeto))
    except (RuntimeError, TypeError):
        return False


# ── Paleta ANSI ───────────────────────────────────────────────────────────────

def _montar_cores_ansi(tema: dict) -> dict:

    return {

        30:  _cor(tema, "terminal", "cores_ansi", "preto",              padrao="#1e1e1e"),
        31:  _cor(tema, "terminal", "cores_ansi", "vermelho",           padrao="#e06c75"),
        32:  _cor(tema, "terminal", "cores_ansi", "verde",              padrao="#4ec994"),
        33:  _cor(tema, "terminal", "cores_ansi", "amarelo",            padrao="#e5c07b"),
        34:  _cor(tema, "terminal", "cores_ansi", "azul",               padrao="#61afef"),
        35:  _cor(tema, "terminal", "cores_ansi", "magenta",            padrao="#c678dd"),
        36:  _cor(tema, "terminal", "cores_ansi", "ciano",              padrao="#56b6c2"),
        37:  _cor(tema, "terminal", "cores_ansi", "branco",             padrao="#cccccc"),
        90:  _cor(tema, "terminal", "cores_ansi", "preto_brilhante",    padrao="#555555"),
        91:  _cor(tema, "terminal", "cores_ansi", "vermelho_brilhante", padrao="#ff8a8a"),
        92:  _cor(tema, "terminal", "cores_ansi", "verde_brilhante",    padrao="#6ee7b7"),
        93:  _cor(tema, "terminal", "cores_ansi", "amarelo_brilhante",  padrao="#ffd89b"),
        94:  _cor(tema, "terminal", "cores_ansi", "azul_brilhante",     padrao="#82c8ff"),
        95:  _cor(tema, "terminal", "cores_ansi", "magenta_brilhante",  padrao="#e5b0ff"),
        96:  _cor(tema, "terminal", "cores_ansi", "ciano_brilhante",    padrao="#7ee8f2"),
        97:  _cor(tema, "terminal", "cores_ansi", "branco_brilhante",   padrao="#ffffff"),
        40:  _cor(tema, "terminal", "cores_ansi", "preto",              padrao="#1e1e1e"),
        41:  _cor(tema, "terminal", "cores_ansi", "vermelho",           padrao="#e06c75"),
        42:  _cor(tema, "terminal", "cores_ansi", "verde",              padrao="#4ec994"),
        43:  _cor(tema, "terminal", "cores_ansi", "amarelo",            padrao="#e5c07b"),
        44:  _cor(tema, "terminal", "cores_ansi", "azul",               padrao="#61afef"),
        45:  _cor(tema, "terminal", "cores_ansi", "magenta",            padrao="#c678dd"),
        46:  _cor(tema, "terminal", "cores_ansi", "ciano",              padrao="#56b6c2"),
        47:  _cor(tema, "terminal", "cores_ansi", "branco",             padrao="#cccccc"),
        100: _cor(tema, "terminal", "cores_ansi", "preto_brilhante",    padrao="#555555"),
        101: _cor(tema, "terminal", "cores_ansi", "vermelho_brilhante", padrao="#ff8a8a"),
        102: _cor(tema, "terminal", "cores_ansi", "verde_brilhante",    padrao="#6ee7b7"),
        103: _cor(tema, "terminal", "cores_ansi", "amarelo_brilhante",  padrao="#ffd89b"),
        104: _cor(tema, "terminal", "cores_ansi", "azul_brilhante",     padrao="#82c8ff"),
        105: _cor(tema, "terminal", "cores_ansi", "magenta_brilhante",  padrao="#e5b0ff"),
        106: _cor(tema, "terminal", "cores_ansi", "ciano_brilhante",    padrao="#7ee8f2"),
        107: _cor(tema, "terminal", "cores_ansi", "branco_brilhante",   padrao="#ffffff"),
    }

# ── Parser ANSI ───────────────────────────────────────────────────────────────

_ANSI_RE = re.compile(
    r'\x1b\[([\d;]*)m|\x1b\[[^m]*[A-Za-z]|\x1b\].*?\x07|([^\x1b]+)',
    re.DOTALL
)

def _parse_ansi(text: str, cores_ansi: dict, cor_fg: str, cor_bg: str): # Nao setamos background por padrao — o widget (stylesheet) cuida disso. # Isso garante que ao trocar o tema o fundo atualiza em todo o terminal, # sem precisar limpar o buffer. Background explicito so para ANSI 40-47/100-107.
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(cor_fg))

    for m in _ANSI_RE.finditer(text):
        seq, chunk = m.group(1), m.group(2)
        if chunk:

            yield chunk, QTextCharFormat(fmt)

        elif seq is not None:
            if seq == "" or seq == "0":
                # reset total: volta ao padrao sem background explicito
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(cor_fg))
            else:
                for code_str in seq.split(";"):
                    try:
                        code = int(code_str)
                    except ValueError:
                        continue
                    if code == 1:
                        fmt.setFontWeight(700)
                    elif code == 3:
                        fmt.setFontItalic(True)
                    elif code == 4:
                        fmt.setFontUnderline(True)
                    elif code in cores_ansi:
                        if 40 <= code <= 47 or 100 <= code <= 107:
                            fmt.setBackground(QColor(cores_ansi[code]))
                        else:
                            fmt.setForeground(QColor(cores_ansi[code]))
                    elif code == 39:
                        fmt.setForeground(QColor(cor_fg))
                    elif code == 49:
                        # reset background: remove cor explicita, herda do widget
                        from PySide6.QtGui import QBrush
                        fmt.setBackground(QBrush())

# ── Widget ────────────────────────────────────────────────────────────────────


__all__ = [name for name in globals() if not name.startswith("__")]
