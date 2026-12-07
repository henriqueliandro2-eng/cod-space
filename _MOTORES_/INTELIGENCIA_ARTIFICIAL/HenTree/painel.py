"""Painel visual da pasta interna ``.hen`` do projeto aberto."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir, QModelIndex, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileSystemModel,
    QLabel,
    QTreeView,
    QVBoxLayout,
    QWidget,
)


class PainelHen(QWidget):
    """Exibe a árvore de memória da IA sem alterar a árvore do projeto."""

    arquivo_selecionado = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pasta_ia: Path | None = None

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

    def set_projeto(self, caminho: str | Path | None) -> None:
        """Atualiza a raiz para ``<projeto>/.hen/ia``."""
        if not caminho:
            self._pasta_ia = None
            self._status.setText("Nenhum projeto aberto")
            self._tree.setVisible(False)
            return

        raiz = Path(caminho).expanduser().resolve()
        pasta_ia = raiz / ".hen" / "ia"
        self._pasta_ia = pasta_ia

        self._status.setText(str(pasta_ia))
        self._tree.setVisible(True)
        self._definir_raiz_ia(pasta_ia)

    def _definir_raiz_ia(self, caminho_ia: Path) -> None:
        """Mantém QFileSystemModel e QTreeView apontados para a raiz correta."""
        caminho_ia.mkdir(parents=True, exist_ok=True)
        self._tree.setRootIndex(
            self._modelo.setRootPath(str(caminho_ia))
        )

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
            self.set_projeto(self._pasta_ia.parent.parent)

    def _ao_abrir_item(self, indice: QModelIndex) -> None:
        caminho = Path(self._modelo.filePath(indice))
        if caminho.is_file():
            self.arquivo_selecionado.emit(str(caminho))
