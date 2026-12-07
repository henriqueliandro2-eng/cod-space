# 📁 _MOTORES_/FileTree/_modelo.py
"""
Modelos Qt para a árvore de arquivos:
  _IconProvider  — QFileSystemModel com ícones qtawesome
  _ProxyOrdem    — proxy que pina .venv / .hen no topo
  _ArvoreArquivos — guias de hierarquia e trilha ativa
  _DelegateGit   — pintura de linhas, status Git e staging
"""

import os

from PySide6.QtCore import (
    QLineF,
    QModelIndex,
    QSortFilterProxyModel,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QFileSystemModel,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeView,
)

from CONFIGURA_ import (
    _TOOLTIP_GIT,
    resolver_icone_arquivo,
    resolver_icone_pasta,
)
from CONFIGURA_.gerenciador_tema import tema_global

from ._auxiliares import _qicon


def _cor_tema(chaves: tuple[str, ...], fallback: str) -> QColor:
    tema = tema_global()
    for chave in chaves:
        valor = tema.cor(chave, "")
        cor = QColor(valor)
        if cor.isValid() and cor.alpha() > 0:
            return cor
    return QColor(fallback)


# ══════════════════════════════════════════════════════════════════════
# _IconProvider — ícones qtawesome por extensão
# ══════════════════════════════════════════════════════════════════════

class _IconProvider(QFileSystemModel):
    """
    Subclasse do QFileSystemModel que sobrescreve data() para
    injetar ícones qtawesome por extensão, usando o pack ativo.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pastas_abertas: set[str] = set()

    @staticmethod
    def _chave_caminho(caminho: str) -> str:
        return os.path.normcase(os.path.abspath(caminho))

    def set_pasta_aberta(self, caminho: str, aberta: bool) -> None:
        chave = self._chave_caminho(caminho)
        if aberta:
            self._pastas_abertas.add(chave)
        else:
            self._pastas_abertas.discard(chave)

        indice = self.index(caminho)
        if indice.isValid():
            self.dataChanged.emit(
                indice, indice, [Qt.ItemDataRole.DecorationRole]
            )

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if role == Qt.DecorationRole and index.column() == 0:
            info = self.fileInfo(index)
            if info.isDir():
                caminho = self._chave_caminho(self.filePath(index))
                aberta = caminho in self._pastas_abertas
                nome_qicon, cor = resolver_icone_pasta(
                    info.fileName(), aberta=aberta
                )
                icone = _qicon(nome_qicon, cor)
                if icone:
                    return icone

            else:
                ext = (
                    ("." + info.suffix()).lower()
                    if info.suffix()
                    else info.fileName().lower()
                )
                if not info.suffix():
                    ext = info.fileName().lower()
                nome_qicon, cor = resolver_icone_arquivo(ext)
                icone = _qicon(nome_qicon, cor)
                if icone:
                    return icone

        return super().data(index, role)


# ══════════════════════════════════════════════════════════════════════
# _ProxyOrdem — pina .venv e .hen no topo da árvore
# ══════════════════════════════════════════════════════════════════════

class _ProxyOrdem(QSortFilterProxyModel):
    # Menor número = mais acima. Pastas não listadas ficam abaixo.
    _PRIORIDADE: dict[str, int] = {".venv": 0, ".hen": 1}
    _IGNORADOS_NOMES: frozenset = frozenset({"__pycache__"})
    _IGNORADOS_SUFIXOS: tuple = (".bak",)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._filtrar_gerados: bool = False

    def set_filtrar_gerados(self, ativo: bool) -> None:
        self._filtrar_gerados = ativo
        self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        if self._filtrar_gerados:
            modelo = self.sourceModel()
            idx    = modelo.index(row, 0, parent)
            nome   = modelo.fileName(idx)
            if nome in self._IGNORADOS_NOMES:
                return False
            for suf in self._IGNORADOS_SUFIXOS:
                if nome.endswith(suf):
                    return False
        return super().filterAcceptsRow(row, parent)

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        modelo  = self.sourceModel()
        nome_e  = modelo.fileName(left)
        nome_d  = modelo.fileName(right)

        rank_e = self._PRIORIDADE.get(nome_e, 999)
        rank_d = self._PRIORIDADE.get(nome_d, 999)

        if rank_e != rank_d:
            return rank_e < rank_d

        eh_dir_e = modelo.isDir(left)
        eh_dir_d = modelo.isDir(right)
        if eh_dir_e != eh_dir_d:
            return eh_dir_e

        return super().lessThan(left, right)


# ══════════════════════════════════════════════════════════════════════
# _ArvoreArquivos — guias de hierarquia e trilha ativa
# ══════════════════════════════════════════════════════════════════════

class _ArvoreArquivos(QTreeView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._caminho_hover = ""
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def _caminho_indice(self, indice: QModelIndex) -> str:
        modelo = self.model()
        if modelo is None or not indice.isValid() or indice.model() is not modelo:
            return ""
        if isinstance(modelo, QSortFilterProxyModel):
            indice = modelo.mapToSource(indice)
            modelo = modelo.sourceModel()
        if modelo is None or not indice.isValid():
            return ""
        caminho = modelo.filePath(indice) if hasattr(modelo, "filePath") else ""
        return os.path.normcase(os.path.normpath(caminho)) if caminho else ""

    def mouseMoveEvent(self, event):
        indice = self.indexAt(event.position().toPoint())
        caminho = self._caminho_indice(indice)
        if caminho != self._caminho_hover:
            self._caminho_hover = caminho
            self.viewport().update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._caminho_hover:
            self._caminho_hover = ""
            self.viewport().update()
        super().leaveEvent(event)

    def _nivel(self, indice: QModelIndex) -> int:
        nivel = 0
        pai = indice.parent()
        raiz = self.rootIndex()
        while pai.isValid() and pai != raiz:
            nivel += 1
            pai = pai.parent()
        return nivel

    def _fim_coluna_trilhas(self, indice: QModelIndex) -> float:
        passo = max(1, self.indentation())
        deslocamento = self.horizontalScrollBar().value()
        return (self._nivel(indice) + 1) * passo - deslocamento

    def _tem_irmao_abaixo(self, indice: QModelIndex) -> bool:
        modelo = self.model()
        if modelo is None:
            return False
        return indice.row() + 1 < modelo.rowCount(indice.parent())

    def _alvos_ativos(self) -> list[str]:
        alvos = [self._caminho_hover] if self._caminho_hover else []
        atual = self.currentIndex()
        if atual.isValid():
            caminho = self._caminho_indice(atual)
            if caminho:
                alvos.append(caminho)
        selecao = self.selectionModel()
        if selecao is not None:
            for indice in selecao.selectedRows(0):
                caminho = self._caminho_indice(indice)
                if caminho:
                    alvos.append(caminho)
        return list(dict.fromkeys(alvos))

    def _trilha_ativa(self, indice: QModelIndex, alvos: list[str]) -> bool:
        caminho = self._caminho_indice(indice)
        if not caminho:
            return False
        for alvo in alvos:
            try:
                comum = os.path.commonpath((caminho, alvo))
            except ValueError:
                continue
            if comum == caminho or comum == alvo:
                return True
        return False

    def drawBranches(self, painter: QPainter, rect, index: QModelIndex):
        if not index.isValid():
            return

        nivel = self._nivel(index)
        passo = max(1, self.indentation())
        deslocamento = self.horizontalScrollBar().value()
        x_nivel = lambda n: (n + 0.5) * passo - deslocamento
        y = rect.center().y()
        alvos = self._alvos_ativos()
        cor_sutil = _cor_tema(
            ("interface.borda", "painel_arquivos.texto_fraco", "interface.texto_fraco"),
            "#888888",
        )
        cor_ativa = _cor_tema(
            (
                "interface.destaque",
                "interface.borda_foco",
                "interface.texto_destaque",
                "painel_arquivos.texto_destaque",
            ),
            "#4a90d9",
        )
        cor_sutil.setAlpha(105)
        cor_ativa.setAlpha(220)

        ancestrais = []
        pai = index.parent()
        raiz = self.rootIndex()
        while pai.isValid() and pai != raiz:
            ancestrais.append(pai)
            pai = pai.parent()
        ancestrais.reverse()

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Trilhas de níveis anteriores continuam apenas quando aquele ramo
        # ainda tem irmãos abaixo. Não se desenha por cima da seta do pai:
        # cada segmento fica dentro da linha do item atualmente pintado.
        for nivel_ancestral, ancestral in enumerate(ancestrais[:-1]):
            if not self._tem_irmao_abaixo(ancestral):
                continue
            cor = cor_ativa if self._trilha_ativa(ancestral, alvos) else cor_sutil
            caneta = QPen(cor, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(caneta)
            x = x_nivel(nivel_ancestral) + 0.5
            painter.drawLine(QLineF(x, rect.top(), x, rect.bottom()))

        x_item = x_nivel(nivel)
        cor_item = cor_ativa if self._trilha_ativa(index, alvos) else cor_sutil
        caneta_item = QPen(
            cor_item, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
        )
        if nivel >= 1:
            x_pai = x_nivel(nivel - 1) + 0.5
            x_conector = x_item - 5
            tem_proximo_irmao = self._tem_irmao_abaixo(index)
            painter.setPen(caneta_item)
            if tem_proximo_irmao:
                # O segmento de lado a lado forma a haste contínua do T
                # para os próximos irmãos.
                painter.drawLine(QLineF(x_pai, rect.top(), x_pai, rect.bottom()))
                painter.drawLine(QLineF(x_pai, y + 0.5, x_conector, y + 0.5))
            else:
                # Último filho: a trilha termina no centro do item com um L
                # arredondado, sem estender a linha abaixo dele.
                raio = min(4.0, passo / 4, max(0.0, y - rect.top()))
                caminho = QPainterPath()
                caminho.moveTo(x_pai, rect.top())
                caminho.lineTo(x_pai, y + 0.5 - raio)
                caminho.quadTo(x_pai, y + 0.5, x_pai + raio, y + 0.5)
                caminho.lineTo(x_conector, y + 0.5)
                painter.drawPath(caminho)

        modelo = self.model()
        try:
            eh_pasta = bool(modelo.hasChildren(index))
        except (AttributeError, RuntimeError):
            eh_pasta = False
        if eh_pasta:
            cor_seta = cor_ativa if self._trilha_ativa(index, alvos) else _cor_tema(
                ("painel_arquivos.texto_fraco", "interface.texto_fraco"),
                "#888888",
            )
            painter.setPen(QPen(cor_seta, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            seta = QPainterPath()
            if self.isExpanded(index):
                seta.moveTo(x_item - 4, y - 1.5)
                seta.lineTo(x_item, y + 2.5)
                seta.lineTo(x_item + 4, y - 1.5)
            else:
                seta.moveTo(x_item - 2, y - 4)
                seta.lineTo(x_item + 2, y)
                seta.lineTo(x_item - 2, y + 4)
            painter.drawPath(seta)
        painter.restore()


# ══════════════════════════════════════════════════════════════════════
# _DelegateGit — símbolo / cor de status git à direita do item
# ══════════════════════════════════════════════════════════════════════

class _DelegateGit(QStyledItemDelegate):
    def __init__(
        self,
        model: QFileSystemModel,
        proxy: _ProxyOrdem,
        status_git: dict,
        staging_checks: dict = None,
        parent=None,
    ):
        super().__init__(parent)
        self._model          = model
        self._proxy          = proxy
        self._status_git     = status_git
        self._staging_checks = staging_checks if staging_checks is not None else {}
        self._staging_ativo  = False
        self._arvore = parent if isinstance(parent, _ArvoreArquivos) else None

    def set_modo_staging(self, ativo: bool) -> None:
        self._staging_ativo = ativo

    def _caminho_src(self, index: QModelIndex) -> str:
        src = self._proxy.mapToSource(index)
        return self._model.filePath(src).replace("\\", "/").lower()

    def createEditor(self, parent, option, index):
        editor = super().createEditor(parent, option, index)
        if editor is not None:
            texto = _cor_tema(("painel_arquivos.texto", "interface.texto"), "#e0e0e0")
            fundo = _cor_tema(("painel_arquivos.fundo", "editor.fundo"), "#111111")
            foco = _cor_tema(
                ("interface.texto_destaque", "painel_arquivos.texto_destaque"),
                "#4a90d9",
            )
            selecao = _cor_tema(
                ("painel_arquivos.item_selecionado", "editor.selecao"), "#264f78"
            )
            editor.setStyleSheet(
                f"QLineEdit {{ background: {fundo.name()}; color: {texto.name()}; "
                f"border: 1px solid {foco.name()}; padding: 2px 4px; "
                f"selection-background-color: {selecao.name()}; }}"
            )
        return editor

    def sizeHint(self, option, index: QModelIndex) -> QSize:
        base = super().sizeHint(option, index)
        altura = max(26, QFontMetrics(option.font).height() + 8)
        return QSize(base.width(), altura)

    @staticmethod
    def _cor_status(status: str) -> QColor:
        chaves = {
            "novo": ("editor.git_adicionado", "painel_git.cor_adicionado"),
            "modificado": ("editor.git_modificado", "painel_git.cor_modificado"),
            "deletado": ("editor.git_deletado", "painel_git.cor_deletado"),
            "renomeado": ("editor.git_modificado", "painel_git.cor_modificado"),
        }
        return _cor_tema(chaves.get(status, ()), "#888888")

    def paint(self, painter: QPainter, option, index: QModelIndex):
        if option.state & QStyle.StateFlag.State_Editing:
            return

        caminho_key = self._caminho_src(index)
        status = self._status_git.get(caminho_key)
        staging = self._staging_ativo and caminho_key in self._staging_checks
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        rect = QRectF(option.rect)
        branch_fim = (
            self._arvore._fim_coluna_trilhas(index)
            if self._arvore is not None
            else rect.left()
        )
        caixa_esquerda = min(
            max(rect.left() + 4, branch_fim + 2),
            rect.right() - 4,
        )
        caixa = QRectF(
            caixa_esquerda,
            rect.top() + 1,
            max(0.0, rect.right() - 4 - caixa_esquerda),
            max(0.0, rect.height() - 2),
        )
        selecionado = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        texto_base = _cor_tema(
            ("painel_arquivos.texto", "interface.texto", "editor.texto"), "#e0e0e0"
        )
        destaque = _cor_tema(
            (
                "interface.destaque",
                "interface.borda_foco",
                "interface.texto_destaque",
                "painel_arquivos.texto_destaque",
            ),
            "#4a90d9",
        )
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if selecionado:
            fundo_selecao = _cor_tema(
                ("painel_arquivos.item_selecionado", "interface.fundo_item_selecionado"),
                "#264f78",
            )
            fundo_selecao.setAlpha(100)
            painter.setBrush(QBrush(fundo_selecao))
            borda = QColor(destaque)
            borda.setAlpha(105)
            painter.setPen(QPen(borda, 1))
            painter.drawRoundedRect(caixa, 6, 6)
            indicador = QRectF(caixa.left() + 1, caixa.top() + 4, 3, max(8, caixa.height() - 8))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(destaque)
            painter.drawRoundedRect(indicador, 1.5, 1.5)
        elif hover:
            fundo_hover = _cor_tema(
                ("painel_arquivos.item_hover", "interface.fundo_item_hover"),
                "#1a1a2e",
            )
            fundo_hover.setAlpha(90)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fundo_hover)
            painter.drawRoundedRect(caixa, 6, 6)

        fonte = QFont(opt.font)
        origem = self._proxy.mapToSource(index)
        eh_pasta = origem.isValid() and self._model.isDir(origem)
        fonte.setWeight(QFont.Weight.DemiBold if eh_pasta else QFont.Weight.Normal)
        painter.setFont(fonte)

        esquerda = max(rect.left() + 8, branch_fim + 6)
        tamanho_icone = 16
        if not opt.icon.isNull():
            icon_rect = QRectF(
                esquerda,
                rect.center().y() - tamanho_icone / 2,
                tamanho_icone,
                tamanho_icone,
            ).toRect()
            opt.icon.paint(painter, icon_rect)
        esquerda += tamanho_icone + 5

        direita = rect.right() - 8
        if staging:
            tamanho = 15
            cb = QRectF(direita - tamanho, rect.center().y() - tamanho / 2, tamanho, tamanho)
            marcado = self._staging_checks.get(caminho_key, True)
            painter.setPen(QPen(destaque if marcado else texto_base, 1.2))
            painter.setBrush(destaque if marcado else Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(cb, 3, 3)
            if marcado:
                caneta = QPen(
                    texto_base,
                    1.7,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
                painter.setPen(caneta)
                marca = QPainterPath()
                marca.moveTo(cb.left() + 3.2, cb.center().y())
                marca.lineTo(cb.left() + 6.1, cb.center().y() + 2.8)
                marca.lineTo(cb.right() - 2.8, cb.top() + 3.2)
                painter.drawPath(marca)
            direita -= tamanho + 7
        elif status:
            tamanho = 16
            badge = QRectF(direita - tamanho, rect.center().y() - tamanho / 2, tamanho, tamanho)
            cor_status = self._cor_status(status)
            fundo_badge = QColor(cor_status)
            fundo_badge.setAlpha(45)
            painter.setBrush(fundo_badge)
            borda_badge = QColor(cor_status)
            borda_badge.setAlpha(130)
            painter.setPen(QPen(borda_badge, 1))
            painter.drawRoundedRect(badge, 4, 4)
            simbolo = {
                "novo": "U",
                "modificado": "M",
                "deletado": "D",
                "renomeado": "R",
            }.get(status, "?")
            fonte_badge = QFont(fonte)
            fonte_badge.setPixelSize(9)
            fonte_badge.setWeight(QFont.Weight.DemiBold)
            painter.setFont(fonte_badge)
            painter.setPen(cor_status)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, simbolo)
            direita -= tamanho + 7

        cor_texto = self._cor_status(status) if status else texto_base
        painter.setPen(cor_texto)
        painter.setFont(fonte)
        texto = QFontMetrics(fonte).elidedText(
            opt.text,
            Qt.TextElideMode.ElideRight,
            max(0, int(direita - esquerda)),
        )
        painter.drawText(
            QRectF(esquerda, rect.top(), max(0, direita - esquerda), rect.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            texto,
        )
        painter.restore()

    @staticmethod
    def _info_arquivo(caminho_real: str) -> str:
        """Retorna 'N linhas  •  X.X KB' para arquivos; '' para pastas/erros."""
        if not os.path.isfile(caminho_real):
            return ""
        try:
            tamanho_kb = os.path.getsize(caminho_real) / 1024
            with open(caminho_real, "r", encoding="utf-8", errors="ignore") as f:
                linhas = sum(1 for _ in f)
            return f"{linhas} linhas  •  {tamanho_kb:.1f} KB"
        except OSError:
            return ""

    def helpEvent(self, event, view, option, index):
        src          = self._proxy.mapToSource(index)
        caminho_real = self._model.filePath(src)
        caminho_key  = caminho_real.replace("\\", "/").lower()
        status       = self._status_git.get(caminho_key)

        partes = []
        if status:
            partes.append(_TOOLTIP_GIT.get(status, ""))
        info = self._info_arquivo(caminho_real)
        if info:
            partes.append(info)

        if partes:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(event.globalPos(), "\n".join(partes), view)
            return True
        return super().helpEvent(event, view, option, index)
