# 📁 _MOTORES_.BUSCAS/command_palette.py
# coding: utf-8
"""Command Palette — popup de comandos conectado ao núcleo via SearchHost."""
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
)
from PySide6.QtCore import Qt
from .busca_comandos import buscar_comandos
from collections.abc import Mapping


def _tema_cor(tema, grupo: str, chave: str, padrao: str) -> str:
    if isinstance(tema, Mapping):
        valores = tema.get(grupo, {})
        if isinstance(valores, Mapping):
            return str(valores.get(chave, padrao))
    return padrao


class CommandPalette(QFrame):
    """
    Popup flutuante para acionar comandos da IDE.

    Uso (núcleo):
        palette = CommandPalette(parent=window, host=search_host)
        palette.mostrar(filtro_inicial="")
    """

    def __init__(self, parent=None, host=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self._host = host
        self._comandos = []
        self._construir_ui()

    # ── Construção ────────────────────────────────────────────────────

    def _construir_ui(self):
        obter_tema = getattr(self._host, "get_theme", None)
        tema = obter_tema() if callable(obter_tema) else {}
        fundo = _tema_cor(tema, "interface", "fundo_painel", "#1a1a2e")
        texto = _tema_cor(tema, "interface", "texto", "#e0e0e0")
        entrada = _tema_cor(tema, "terminal", "fundo", "#0d0d0d")
        borda = _tema_cor(tema, "interface", "borda", "#4a90d9")
        selecionado = _tema_cor(tema, "interface", "fundo_item_selecionado", "#264f78")
        self.setObjectName("command_palette")
        self.setStyleSheet(f"""
            #command_palette {{
                background-color: {fundo};
                border: 1px solid {borda};
                border-radius: 6px;
            }}
            QLineEdit {{
                background-color: {entrada};
                color: {texto};
                border: none;
                border-bottom: 1px solid #333;
                border-radius: 0;
                padding: 8px 12px;
                font-size: 14px;
            }}
            QListWidget {{
                background-color: {fundo};
                color: {texto};
                border: none;
                font-size: 13px;
            }}
            QListWidget::item {{ padding: 6px 12px; }}
            QListWidget::item:selected {{ background-color: {selecionado}; }}
            QListWidget::item:hover    {{ background-color: #2a2a4a; }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._input = QLineEdit()
        self._input.setPlaceholderText("Digite um comando…")
        self._input.setFixedWidth(420)
        layout.addWidget(self._input)

        self._lista = QListWidget()
        self._lista.setFixedWidth(420)
        self._lista.setMaximumHeight(300)
        layout.addWidget(self._lista)

        self._input.textChanged.connect(self._filtrar)
        self._input.returnPressed.connect(self._executar_selecionado)
        self._lista.itemActivated.connect(self._ao_ativar)

    # ── API pública ───────────────────────────────────────────────────

    def mostrar(self, filtro: str = ""):
        """Posiciona no centro da janela pai, preenche e exibe."""
        self._carregar_comandos()
        self._input.setText(filtro)
        self._filtrar(filtro)
        self._centralizar()
        self.show()
        self._input.setFocus()
        self._input.selectAll()

    # ── Lógica interna ────────────────────────────────────────────────

    def _carregar_comandos(self):
        self._comandos = buscar_comandos("", self._host)

    def _filtrar(self, texto: str):
        self._lista.clear()
        filtro = texto.lower()
        for cmd in self._comandos:
            if not filtro or filtro in cmd.titulo.lower():
                item = QListWidgetItem(cmd.titulo)
                item.setData(Qt.UserRole, cmd)
                self._lista.addItem(item)
        if self._lista.count():
            self._lista.setCurrentRow(0)
        altura = min(self._lista.count() * 34 + 4, 300)
        self._lista.setFixedHeight(max(altura, 34))
        self.adjustSize()

    def _executar_selecionado(self):
        item = self._lista.currentItem()
        if item:
            self._ao_ativar(item)

    def _ao_ativar(self, item: QListWidgetItem):
        cmd = item.data(Qt.UserRole)
        self.hide()
        if cmd and cmd.acao:
            try:
                cmd.acao()
            except Exception as exc:
                informar = getattr(self._host, "show_status", None)
                if callable(informar):
                    informar(f"Não foi possível executar o comando: {exc}", 5000)
                from LOG_.log import log

                log.erro(
                    "command_palette.py",
                    "_ao_ativar",
                    "falha ao executar comando da busca",
                    str(exc),
                )

    def _centralizar(self):
        pai = self.parentWidget()
        if not pai:
            return
        centro = pai.mapToGlobal(pai.rect().center())
        self.adjustSize()
        self.move(centro - self.rect().center())

    # ── Navegação por teclado ─────────────────────────────────────────

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            self.hide()
        elif key == Qt.Key_Down:
            row = min(self._lista.currentRow() + 1, self._lista.count() - 1)
            self._lista.setCurrentRow(row)
        elif key == Qt.Key_Up:
            row = max(self._lista.currentRow() - 1, 0)
            self._lista.setCurrentRow(row)
        else:
            super().keyPressEvent(event)
