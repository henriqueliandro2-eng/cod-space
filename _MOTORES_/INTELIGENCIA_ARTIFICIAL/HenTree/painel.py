"""Painel visual da pasta interna ``.hen`` do projeto aberto."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir, QEvent, QFileSystemWatcher, QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileSystemModel,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema


class PainelHen(QWidget):
    """Exibe a árvore de memória da IA sem alterar a árvore do projeto."""

    arquivo_selecionado = Signal(str)
    zerar_ia_solicitado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pasta_ia: Path | None = None
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._ao_alteracao_disco)
        self._watcher.fileChanged.connect(self._ao_alteracao_disco)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._titulo = QLabel("IATree")
        self._titulo.setObjectName("painel_hen_titulo")
        layout.addWidget(self._titulo)

        self._status = QLabel("Nenhum projeto aberto")
        self._status.setObjectName("painel_hen_status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._modelo = QFileSystemModel(self)
        self._modelo.setReadOnly(True)
        self._modelo.setFilter(
            QDir.Filter.AllDirs
            | QDir.Filter.Files
            | QDir.Filter.NoDotAndDotDot
            | QDir.Filter.Hidden
        )

        self._tree = QTreeView(self)
        self._tree.setModel(self._modelo)
        self._modelo.directoryLoaded.connect(self._ao_diretorio_carregado)
        self._tree.setHeaderHidden(True)
        self._tree.setAnimated(True)
        self._tree.setIndentation(12)
        self._tree.setRootIsDecorated(True)
        self._tree.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self._tree.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self._tree.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        for coluna in range(1, 4):
            self._tree.hideColumn(coluna)
        self._tree.doubleClicked.connect(self._ao_abrir_item)
        self._tree.setVisible(False)
        layout.addWidget(self._tree, 1)

        barra_acoes = QHBoxLayout()
        barra_acoes.setContentsMargins(6, 4, 6, 5)
        barra_acoes.setSpacing(6)

        self._btn_atualizar = QPushButton("Atualizar")
        self._btn_atualizar.setObjectName("btn_ia_tree_atualizar")
        self._btn_atualizar.setIcon(icone_tema("mdi.refresh"))
        self._btn_atualizar.setToolTip("Recarregar .hen/ia do disco")
        self._btn_atualizar.clicked.connect(self.recarregar)

        self._btn_zerar = QPushButton("Apagar tudo / Zerar IA")
        self._btn_zerar.setObjectName("btn_ia_tree_zerar")
        self._btn_zerar.setIcon(icone_tema("mdi.delete-sweep-outline"))
        self._btn_zerar.setToolTip("Apagar todo o estado da IA deste projeto")
        self._btn_zerar.clicked.connect(self._confirmar_zerar_ia)

        barra_acoes.addWidget(self._btn_atualizar)
        barra_acoes.addWidget(self._btn_zerar)
        barra_acoes.addStretch()
        layout.addLayout(barra_acoes)
        self._aplicar_tema()

    def set_projeto(self, caminho: str | Path | None) -> None:
        """Atualiza a raiz para ``<projeto>/.hen/ia``."""
        if not caminho:
            self._pasta_ia = None
            self._status.setText("Nenhum projeto aberto")
            self._tree.setVisible(False)
            self._reconfigurar_watcher()
            return

        raiz = Path(caminho).expanduser().resolve()
        pasta_ia = raiz / ".hen" / "ia"
        self._pasta_ia = pasta_ia

        self._status.setText(str(pasta_ia))
        self._tree.setVisible(True)
        self._definir_raiz_ia(pasta_ia)
        self._reconfigurar_watcher()

    def _definir_raiz_ia(self, caminho_ia: Path) -> None:
        """Mantém QFileSystemModel e QTreeView apontados para a raiz correta."""
        caminho_ia.mkdir(parents=True, exist_ok=True)
        self._modelo.setRootPath("")
        self._tree.setRootIndex(QModelIndex())
        indice_raiz = self._modelo.setRootPath(str(caminho_ia))
        self._tree.setRootIndex(indice_raiz)
        self._status.setText(
            str(caminho_ia)
            if any(caminho_ia.iterdir())
            else f"Pasta vazia: {caminho_ia}"
        )

    def _reconfigurar_watcher(self) -> None:
        """Observa a pasta IA e seus pais para capturar deleções externas."""
        caminhos = self._watcher.directories()
        if caminhos:
            self._watcher.removePaths(caminhos)
        caminhos = self._watcher.files()
        if caminhos:
            self._watcher.removePaths(caminhos)
        if self._pasta_ia is None:
            return
        candidatos = (
            self._pasta_ia,
            self._pasta_ia.parent,
            self._pasta_ia.parent.parent,
        )
        existentes = [str(p) for p in candidatos if p.is_dir()]
        if existentes:
            self._watcher.addPaths(existentes)

    def _desobservar_ia(self) -> None:
        """Remove a pasta IA do watcher antes de apagar/recriar."""
        caminhos = self._watcher.directories()
        if caminhos:
            self._watcher.removePaths(caminhos)
        arquivos = self._watcher.files()
        if arquivos:
            self._watcher.removePaths(arquivos)

    def _ao_alteracao_disco(self, _caminho: str) -> None:
        self.recarregar()

    def _confirmar_zerar_ia(self) -> None:
        resposta = QMessageBox.question(
            self,
            "Apagar todo o estado da IA?",
            "Isso removerá permanentemente todo o conteúdo de .hen/ia "
            "do projeto atual, incluindo histórico, memória, estado SQLite "
            "e arquivos de interrogação.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return
        self._desobservar_ia()
        self.zerar_ia_solicitado.emit()
        self.recarregar()

    def _ao_diretorio_carregado(self, caminho: str) -> None:
        indice = self._modelo.index(caminho)
        if indice.isValid():
            self._ocultar_arquivos_tecnicos(indice)

    def _ocultar_arquivos_tecnicos(self, indice_pasta: QModelIndex) -> None:
        for linha in range(self._modelo.rowCount(indice_pasta)):
            indice_item = self._modelo.index(linha, 0, indice_pasta)
            nome = self._modelo.fileName(indice_item).casefold()
            ocultar = (
                nome == "__pycache__"
                or nome.endswith((".db-shm", ".db-wal"))
            )
            self._tree.setRowHidden(linha, indice_pasta, ocultar)

    def recarregar(self) -> None:
        """Reaponta o modelo para a pasta .hen/ia atual."""
        if self._pasta_ia is not None:
            self._definir_raiz_ia(self._pasta_ia)
            self._reconfigurar_watcher()

    def showEvent(self, event: QEvent) -> None:
        super().showEvent(event)
        self.recarregar()

    def atualizar_tema(self, _tema: dict | None = None) -> None:
        self._aplicar_tema()

    def _aplicar_tema(self) -> None:
        tema = tema_global()
        fundo = tema.cor("interface.fundo_item_hover", "#20242a")
        texto = tema.cor("interface.texto", "#e7e7e7")
        texto_fraco = tema.cor("interface.texto_fraco", "#9aa5a0")
        borda = tema.cor("interface.borda", "#3a4148")
        perigo = tema.cor("interface.erro", "#d65f5f")
        estilo = f"""
            QPushButton {{
                background-color: {fundo};
                color: {texto};
                border: 1px solid {borda};
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 11px;
            }}
            QPushButton:hover {{
                border-color: {texto_fraco};
            }}
            QPushButton#btn_ia_tree_zerar {{
                color: {perigo};
            }}
        """
        self.setStyleSheet(estilo)
        self._btn_atualizar.setIcon(icone_tema("mdi.refresh"))
        self._btn_zerar.setIcon(icone_tema("mdi.delete-sweep-outline"))

    def _ao_abrir_item(self, indice: QModelIndex) -> None:
        caminho = Path(self._modelo.filePath(indice))
        if caminho.is_file():
            self.arquivo_selecionado.emit(str(caminho))
