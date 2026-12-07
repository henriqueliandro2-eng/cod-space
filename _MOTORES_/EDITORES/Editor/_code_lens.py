# 📁 _MOTORES_.EDITORES/EDITORES/_code_lens.py
"""_CodeLensOverlay — desenha "· N usos" inline após def/class no viewport."""
import re as _re
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtGui     import QPainter, QFont, QFontMetrics, QColor, QCursor
from PySide6.QtCore    import QObject, QEvent, QTimer, Qt
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.recursos_editor import CODELENS_CACHE_ATIVO

_RE_DEF_CLASS_LENS = _re.compile(r"^\s*(def |async def |class )")

class _CodeLensOverlay(QObject):
    """
    Instala eventFilter no viewport do editor.
    Desenha o label "· N usos" na mesma linha da def/class, após o texto.
    Clique e hover tratados pelo CodeEditor via checar_clique/checar_hover.
    """

    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor
        self._lens_rects: list = []   # (x1, y1, x2, y2, nome, arquivo, linha)
        self._codelens_cache_ativo = CODELENS_CACHE_ATIVO
        self._cache_codelens = ()
        self._fonte_cache_codelens = None
        self._cache_codelens_sujo = True
        self._cache_codelens_aguardando_delta = False
        self._hitboxes_codelens_validos = False
        self._timer_cache_codelens = QTimer(self)
        self._timer_cache_codelens.setSingleShot(True)
        self._timer_cache_codelens.timeout.connect(
            self._recalcular_cache_codelens
        )
        editor.viewport().installEventFilter(self)
        if self._codelens_cache_ativo:
            editor.installEventFilter(self)
            editor.verticalScrollBar().valueChanged.connect(
                self._invalidar_cache_rolagem
            )
            editor.horizontalScrollBar().valueChanged.connect(
                self._invalidar_cache_horizontal
            )
            editor.updateRequest.connect(self._ao_update_request)
            editor.textChanged.connect(self._invalidar_cache_imediato)
            self._invalidar_cache_imediato()

    # DEPOIS
    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        editor = self._editor
        if obj is editor:
            if self._codelens_cache_ativo and event.type() in (
                QEvent.Resize, QEvent.FontChange, QEvent.StyleChange,
            ):
                self._invalidar_cache_imediato()
            return False
        try:
            if obj is not editor.viewport():

                return False

        except RuntimeError:

            return False

        if event.type() == QEvent.Paint:
            QPlainTextEdit.paintEvent(editor, event)
            self._desenhar(event)
            self._desenhar_cursor()

            return True

        if self._codelens_cache_ativo and event.type() in (
            QEvent.Resize, QEvent.FontChange, QEvent.LayoutRequest,
        ):
            self._invalidar_cache_imediato()

        return False

    def _invalidar_cache_imediato(self, *_):
        self._invalidar_cache_codelens(0)

    def _invalidar_cache_rolagem(self, *_):
        if not self._codelens_cache_ativo:
            return
        self._cache_codelens_sujo = True
        self._cache_codelens_aguardando_delta = True
        self._hitboxes_codelens_validos = False
        self._timer_cache_codelens.start(80)
        self._restaurar_cursor_texto_se_lens()

    def _invalidar_cache_horizontal(self, *_):
        self._invalidar_cache_codelens(80)

    def _ao_update_request(self, _rect, dy: int):
        if dy:
            if not self._codelens_cache_ativo:
                return
            self._cache_codelens_sujo = True
            self._timer_cache_codelens.start(80)
            self._deslocar_cache_codelens(dy)
        elif self._cache_codelens_aguardando_delta:
            self._invalidar_cache_codelens(80)

    def _deslocar_cache_codelens(self, dy: int) -> None:
        self._cache_codelens_aguardando_delta = False
        self._cache_codelens = tuple(
            (
                x, y_texto + dy, texto,
                (x1, y1 + dy, x2, y2 + dy),
            )
            for x, y_texto, texto, (x1, y1, x2, y2) in self._cache_codelens
        )
        self._lens_rects = [
            (x1, y1 + dy, x2, y2 + dy, nome, arquivo, linha)
            for x1, y1, x2, y2, nome, arquivo, linha in self._lens_rects
        ]
        # A cópia deslocada continua útil para pintura durante a rolagem,
        # mas não deve aceitar cliques até o recálculo publicar ambos juntos.
        self._hitboxes_codelens_validos = False

    def _invalidar_cache_codelens(self, atraso_ms: int) -> None:
        self.invalidar_cache_codelens(atraso_ms)

    def invalidar_cache_codelens(self, atraso_ms: int = 0) -> None:
        if not self._codelens_cache_ativo:
            return
        self._cache_codelens_sujo = True
        self._cache_codelens = ()
        self._lens_rects = []
        self._cache_codelens_aguardando_delta = False
        self._hitboxes_codelens_validos = False
        self._timer_cache_codelens.start(max(0, int(atraso_ms)))
        self._restaurar_cursor_texto_se_lens()

    def _restaurar_cursor_texto_se_lens(self) -> None:
        if getattr(self, "_estava_em_lens", False):
            self._editor.viewport().setCursor(Qt.IBeamCursor)
            self._estava_em_lens = False

    # ⚠️  except genérico vazio
    def _desenhar_cursor(self):
        """
        Desenha:
          1) cursor principal personalizado (via _GerenciadorCursorPersonalizado)
          2) barras de cursor em cada posição extra do multi-cursor
        """
        editor     = self._editor
        cursor_mgr = getattr(editor, "_cursor_mgr", None)
        multi      = getattr(editor, "_multi_cursor", None)
        has_multi  = (multi is not None and multi.esta_ativo()
                      and getattr(multi, "_cursores_extras", None))

        if cursor_mgr is None and not has_multi:

            return

        painter = QPainter(editor.viewport())

        # ── cursor principal ──────────────────────────────────────────
        if cursor_mgr is not None:
            cursor_mgr.desenhar(painter, editor)

        # ── cursores extras — mesmo pipeline do principal ─────────────
        if has_multi:
            painter.save()
            for c_extra in multi._cursores_extras:
                try:
                    if cursor_mgr is not None:
                        cursor_mgr.desenhar_extra(painter, editor, c_extra)
                    else:
                        from PySide6.QtGui import QBrush, QColor as _QColor
                        rect = editor.cursorRect(c_extra)
                        fm   = editor.fontMetrics()
                        w    = max(8, fm.averageCharWidth())
                        painter.setPen(Qt.NoPen)
                        painter.setBrush(QBrush(_QColor("#ff9800")))
                        painter.drawRect(rect.x(), rect.top(), w, rect.height())
                except Exception:
                    pass
            painter.restore()

        painter.end()

    def checar_clique(self, pos) -> bool:
        """Retorna True se o clique foi num label CodeLens e abre Find References."""
        if (
            self._codelens_cache_ativo
            and not self._hitboxes_codelens_validos
        ):
            return False
        for x1, y1, x2, y2, nome, arquivo, linha in self._lens_rects:
            if x1 <= pos.x() <= x2 and y1 <= pos.y() <= y2:
                self._editor._find_refs.buscar_com_arquivo(nome, arquivo, linha)

                return True

        return False

    def checar_hover(self, pos):
        """Atualiza cursor só quando está em cima de um label CodeLens."""
        from PySide6.QtGui import QCursor
        if (
            self._codelens_cache_ativo
            and not self._hitboxes_codelens_validos
        ):
            self._restaurar_cursor_texto_se_lens()
            return
        em_lens = any(
            x1 <= pos.x() <= x2 and y1 <= pos.y() <= y2
            for x1, y1, x2, y2, *_ in self._lens_rects
        )
        if em_lens:
            self._editor.viewport().setCursor(QCursor(Qt.PointingHandCursor))
        elif getattr(self, '_estava_em_lens', False):
            self._editor.viewport().setCursor(QCursor(Qt.IBeamCursor))
        self._estava_em_lens = em_lens

    # ⚠️  função grande (148 linhas)
    def _desenhar(self, event):
        editor  = self._editor
        painter = QPainter(editor.viewport())

        # Régua visual — sempre na borda direita do viewport (= borda esquerda da ReguaErros)
        _x_regua = editor.viewport().width() - 1
        painter.setPen(QColor(tema_global().cor("editor.guia_quebra_linha", "#2a2a3a")))
        painter.drawLine(_x_regua, 0, _x_regua, editor.viewport().height())

        # ── Linhas de caderno (papel pautado) — só quando o provider pede ──
        # Hoje: henProvider (.hen) tem estilo_visual='caderno'.
        try:
            from _MOTORES_.EDITORES.Mult_Linguas import get_provider
            import os as _os_caderno
            _fp_caderno  = getattr(EDITORES, 'file_path', None) or ''
            _ext_caderno = _os_caderno.path.splitext(_fp_caderno)[1].lower()
            _eh_caderno  = get_provider(_ext_caderno).estilo_visual == 'caderno'
        except Exception:
            _eh_caderno = False

        if _eh_caderno:
            painter.setPen(QColor(tema_global().cor("editor.guia_quebra_linha", "#3a3a4a")))
            _bloco_cd = editor.firstVisibleBlock()
            _geo_cd   = editor.blockBoundingGeometry(_bloco_cd).translated(editor.contentOffset())
            _topo_cd  = int(_geo_cd.top())
            while _bloco_cd.isValid() and _topo_cd <= editor.viewport().height():
                _alt_cd = int(editor.blockBoundingRect(_bloco_cd).height())
                if _bloco_cd.isVisible():
                    _y_base = _topo_cd + _alt_cd - 1
                    painter.drawLine(0, _y_base, editor.viewport().width(), _y_base)
                _topo_cd += _alt_cd
                _bloco_cd = _bloco_cd.next()

        # ── Indent guides ─────────────────────────────────────────────
        # Desabilitado para o editor .hen (estilo caderno / texto corrido).
        # Guias APENAS em linhas com conteúdo real (não vazia, não só-espaço).
        # Linhas completamente vazias ou com apenas whitespace NÃO recebem guia.
        if _eh_caderno:
            painter.end()
            return
        fm_ig          = editor.fontMetrics()
        largura_espaco = fm_ig.horizontalAdvance(' ')
        try:
            from CONFIGURA_.gerenciador_configurar import config_global
            tab_size = int(config_global().obter("editor", "tab_tamanho", 4))
        except Exception:
            tab_size = 4
        cor_guide = tema_global().qcolor("editor.guia_quebra_linha", "#2d3d2d")
        painter.setPen(cor_guide)

        bloco_ig = editor.firstVisibleBlock()
        geo_ig   = editor.blockBoundingGeometry(bloco_ig).translated(editor.contentOffset())
        topo_ig  = int(geo_ig.top())
        offset_x = int(editor.contentOffset().x())

        while bloco_ig.isValid() and topo_ig <= editor.viewport().height():
            altura_ig = int(editor.blockBoundingRect(bloco_ig).height())
            if bloco_ig.isVisible():
                texto_ig = bloco_ig.text()
                # Só desenha em linhas que têm conteúdo real (ignora vazias e só-espaço)
                if texto_ig.strip():
                    leading = texto_ig[: len(texto_ig) - len(texto_ig.lstrip())]
                    col = 0
                    for _ch in leading:
                        col = (col // tab_size + 1) * tab_size if _ch == '\t' else col + 1
                    nivel = col // tab_size
                    for n in range(nivel):
                        x_guide = offset_x + int(n * tab_size * largura_espaco)
                        painter.drawLine(x_guide, topo_ig, x_guide, topo_ig + altura_ig)
            topo_ig  += altura_ig
            bloco_ig  = bloco_ig.next()
        # ── fim indent guides ──────────────────────────────────────────

        # ── Reticências (...) nos cabeçalhos colapsados (2.1) ─────────
        _fold_regs = getattr(editor, '_fold_regions', [])
        if _fold_regs:
            _colapsados = {
                r.start_block.blockNumber()
                for r in _fold_regs if r.collapsed
            }
            if _colapsados:
                _fonte_ret = QFont(editor.font())
                _fonte_ret.setItalic(True)
                painter.setFont(_fonte_ret)
                _fm_ret  = painter.fontMetrics()
                try:
                    _cor_ret = tema_global().qcolor(
                        "editor.numero_linha", "#7094A1"
                    )
                except Exception:
                    _cor_ret = QColor("#7094A1")
                painter.setPen(_cor_ret)
                _fm_ed   = editor.fontMetrics()
                _bloco_r = editor.firstVisibleBlock()
                _geo_r   = editor.blockBoundingGeometry(_bloco_r).translated(
                    editor.contentOffset()
                )
                _topo_r  = int(_geo_r.top())
                _ox      = int(editor.contentOffset().x())
                while _bloco_r.isValid() and _topo_r <= editor.viewport().height():
                    _alt_r = int(editor.blockBoundingRect(_bloco_r).height())
                    if (_bloco_r.isVisible()
                            and _bloco_r.blockNumber() in _colapsados):
                        _txt_r = _bloco_r.text()
                        _x_r   = _ox + _fm_ed.horizontalAdvance(_txt_r) + 6
                        _y_r   = _topo_r + (
                            _alt_r + _fm_ret.ascent() - _fm_ret.descent()
                        ) // 2
                        painter.drawText(_x_r, _y_r, "  ···")
                    _topo_r  += _alt_r
                    _bloco_r  = _bloco_r.next()
                painter.setFont(editor.font())  # restaura fonte do editor
        # ── fim reticências ───────────────────────────────────────────

        if self._codelens_cache_ativo:
            self._desenhar_cache_codelens(painter)
        else:
            self._desenhar_codelens_legado(painter)
        painter.end()

    def _desenhar_codelens_legado(self, painter):
        editor = self._editor
        usages = getattr(editor.area_numeros, "_usages", {})
        if not usages:
            self._lens_rects.clear()
            return

        self._lens_rects.clear()
        fonte = QFont("Consolas", 8)
        fonte.setItalic(True)
        painter.setFont(fonte)
        fm = painter.fontMetrics()
        cor_normal = QColor("#4a4a6a")
        cor_hover = QColor("#8888aa")
        mouse_pos = editor.viewport().mapFromGlobal(QCursor.pos())

        bloco = editor.firstVisibleBlock()
        numero = bloco.blockNumber()
        geo = editor.blockBoundingGeometry(bloco).translated(
            editor.contentOffset()
        )
        topo = int(geo.top())
        fm_editor = editor.fontMetrics()

        while bloco.isValid() and topo <= editor.viewport().height():
            altura = int(editor.blockBoundingRect(bloco).height())
            linha = numero + 1
            texto = bloco.text()
            if bloco.isVisible() and _RE_DEF_CLASS_LENS.match(texto) and linha in usages:
                cnt = usages[linha]
                label = f"  ·  {cnt} uso{'s' if cnt != 1 else ''}"
                x = int(editor.contentOffset().x()) + fm_editor.horizontalAdvance(texto) + 6
                y1 = topo
                y2 = topo + altura
                x2 = x + fm.horizontalAdvance(label)
                em_hover = (
                    x <= mouse_pos.x() <= x2
                    and y1 <= mouse_pos.y() <= y2
                )
                painter.setPen(cor_hover if em_hover else cor_normal)
                y_texto = topo + (altura + fm.ascent() - fm.descent()) // 2
                painter.drawText(x, y_texto, label)
                nome_fn = _extrair_nome_lens(texto)
                arquivo = getattr(editor, "file_path", None) or ""
                self._lens_rects.append(
                    (x, y1, x2, y2, nome_fn, arquivo, linha)
                )

            topo += altura
            bloco = bloco.next()
            numero += 1

    def _recalcular_cache_codelens(self):
        if not self._codelens_cache_ativo:
            return
        editor = self._editor
        usages = getattr(editor.area_numeros, "_usages", {})
        cache = []
        rects = []
        fonte = QFont("Consolas", 8)
        fonte.setItalic(True)
        fm = QFontMetrics(fonte, editor.viewport())
        fm_editor = editor.fontMetrics()

        bloco = editor.firstVisibleBlock()
        if bloco.isValid():
            geo = editor.blockBoundingGeometry(bloco).translated(
                editor.contentOffset()
            )
            topo = int(geo.top())
            numero = bloco.blockNumber()
            while bloco.isValid() and topo <= editor.viewport().height():
                altura = int(editor.blockBoundingRect(bloco).height())
                linha = numero + 1
                texto = bloco.text()
                if (
                    bloco.isVisible()
                    and usages
                    and _RE_DEF_CLASS_LENS.match(texto)
                    and linha in usages
                ):
                    cnt = usages[linha]
                    label = f"  ·  {cnt} uso{'s' if cnt != 1 else ''}"
                    x = (
                        int(editor.contentOffset().x())
                        + fm_editor.horizontalAdvance(texto)
                        + 6
                    )
                    y1 = topo
                    y2 = topo + altura
                    x2 = x + fm.horizontalAdvance(label)
                    y_texto = topo + (
                        altura + fm.ascent() - fm.descent()
                    ) // 2
                    nome_fn = _extrair_nome_lens(texto)
                    arquivo = getattr(editor, "file_path", None) or ""
                    cache.append((x, y_texto, label, (x, y1, x2, y2)))
                    rects.append(
                        (x, y1, x2, y2, nome_fn, arquivo, linha)
                    )

                topo += altura
                bloco = bloco.next()
                numero += 1

        # Publica desenho e áreas clicáveis no mesmo ciclo: não há hitbox
        # usando geometria de uma versão anterior do cache.
        self._fonte_cache_codelens = fonte
        self._cache_codelens = tuple(cache)
        self._lens_rects = rects
        self._cache_codelens_sujo = False
        self._cache_codelens_aguardando_delta = False
        self._hitboxes_codelens_validos = True
        editor.viewport().update()

    def _desenhar_cache_codelens(self, painter):
        if (
            self._cache_codelens_aguardando_delta
            or not self._cache_codelens
        ):
            return
        editor = self._editor
        mouse_pos = editor.viewport().mapFromGlobal(QCursor.pos())
        cor_normal = QColor("#4a4a6a")
        cor_hover = QColor("#8888aa")
        painter.save()
        painter.setFont(self._fonte_cache_codelens)
        for x, y_texto, label, rect in self._cache_codelens:
            x1, y1, x2, y2 = rect
            em_hover = (
                x1 <= mouse_pos.x() <= x2
                and y1 <= mouse_pos.y() <= y2
            )
            painter.setPen(cor_hover if em_hover else cor_normal)
            painter.drawText(x, y_texto, label)
        painter.restore()

def _extrair_nome_lens(texto: str) -> str:
    m = _re.match(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)", texto)

    return m.group(1) if m else ""
