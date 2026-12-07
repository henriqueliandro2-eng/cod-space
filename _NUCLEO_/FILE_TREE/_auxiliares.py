# 📁 _MOTORES_/FileTree/_auxiliares.py
"""
Helpers de estilo, cache de ícones e widget MenuRecenteProjeto.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema


# ─── Helpers de cor/estilo ────────────────────────────────────────────────────

def _c(chave: str, fb: str) -> str:
    try:
        return tema_global().cor(chave, fb)
    except Exception:
        return fb


def _estilo_btn_icone(seletor: str = "QPushButton") -> str:
    hover = _c("interface.fundo_item_hover", "#1a1a2e")
    texto = _c("interface.texto_fraco", "#888888")
    ativo = _c("interface.texto", "#e0e0e0")
    return (
        f"{seletor} {{"
        f"  background: transparent; color: {texto};"
        f"  border: none; border-radius: 3px;"
        f"  padding: 0 4px; font-size: 11px;"
        f"}}"
        f"{seletor}:hover {{ background: {hover}; color: {ativo}; }}"
        f"{seletor}:checked {{ color: {ativo}; background: {hover}; }}"
    )


def _estilo_barra() -> str:
    fundo = _c("editor.fundo_calha", "#020202")
    return f"background-color: {fundo};"


def _estilo_btn_id(obj_name: str) -> str:
    hover = _c("interface.fundo_item_hover", "#1a1a2e")
    return f"""
        QPushButton#{obj_name} {{
            background: transparent;
            border: none;
        }}
        QPushButton#{obj_name}:hover {{
            background: {hover};
        }}
        """


# ─── Cache de ícones ──────────────────────────────────────────────────────────

_cache_icones: dict = {}


def _qicon(nome: str, cor: str, tamanho: int = 14) -> QIcon | None:
    """Retorna QIcon do qtawesome com fallback silencioso."""
    chave = f"{nome}:{cor}:{tamanho}"
    if chave in _cache_icones:
        return _cache_icones[chave]
    try:
        icone = icone_tema(nome, color=cor, scale_factor=1.0)
        _cache_icones[chave] = icone
        return icone
    except Exception:
        _cache_icones[chave] = None
        return None


# ─── Widget de barra superior ─────────────────────────────────────────────────

class MenuRecenteProjeto(QWidget):
    menu_clicado      = Signal()
    recentes_clicado  = Signal()
    abrir_pasta       = Signal()
    projeto_clicado   = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(28)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"BarraEsquerda {{ {_estilo_barra()} }}")

        self._lay = QHBoxLayout(self)
        lay = self._lay
        lay.setContentsMargins(5, 2, 5, 2)
        lay.setSpacing(3)

        self._btn_recentes_ide = QToolButton()
        self._btn_recentes_ide.setIcon(icone_tema("mdi6.folder-clock"))
        self._btn_recentes_ide.setFixedSize(24, 24)
        self._btn_recentes_ide.setToolTip("Recentes")
        self._btn_recentes_ide.setCursor(Qt.PointingHandCursor)
        self._btn_recentes_ide.setStyleSheet(_estilo_btn_icone("QToolButton"))
        self._btn_recentes_ide.clicked.connect(self.recentes_clicado)
        lay.addWidget(self._btn_recentes_ide)

        self._lbl_projeto = QLabel("— projeto —")
        self._lbl_projeto.setStyleSheet(self._estilo_rotulo_projeto())
        self._lbl_projeto.setCursor(Qt.PointingHandCursor)
        self._lbl_projeto.mousePressEvent = lambda e: self.projeto_clicado.emit()
        lay.addWidget(self._lbl_projeto)
        lay.addStretch(1)

    @staticmethod
    def _estilo_rotulo_projeto() -> str:
        cor = _c(
            "painel_arquivos.cabecalho_texto",
            _c("painel_arquivos.texto_destaque", "#4a90d9"),
        )
        return (
            f"color: {cor}; font-size: 13px; font-weight: bold; "
            "background: transparent;"
        )

    def set_projeto(self, nome: str):
        self._lbl_projeto.setText(nome)

    def atualizar_tema(self):
        self.setStyleSheet(f"BarraEsquerda {{ {_estilo_barra()} }}")
        self._btn_recentes_ide.setStyleSheet(_estilo_btn_icone("QToolButton"))
        self._btn_recentes_ide.setIcon(icone_tema("mdi6.folder-clock"))
        self._lbl_projeto.setStyleSheet(self._estilo_rotulo_projeto())
