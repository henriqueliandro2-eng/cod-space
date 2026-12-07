# COMPARTILHADO_/loading_overlay.py
"""
LoadingOverlay — overlay animado por janela para operações demoradas no hen IDE.

Bloqueia cliques apenas na janela-pai e em seus widgets filhos.
Sem botões. Fecha apenas programaticamente via fechar().

────────────────────────────────────────────────────────────────────────────
USO BÁSICO (mixin_projeto.py / qualquer mixin)
────────────────────────────────────────────────────────────────────────────

    from COMPARTILHADO_.UTILITARIOS.loading_overlay import LoadingOverlay

    overlay = LoadingOverlay(self, mensagem="Abrindo projeto...")
    overlay.show()
    QApplication.processEvents()   # garante 1 frame renderizado antes de travar

    try:
        self._fazer_trabalho_pesado()
    finally:
        overlay.fechar()

────────────────────────────────────────────────────────────────────────────
ATUALIZAR MENSAGEM EM TEMPO DE EXECUÇÃO
────────────────────────────────────────────────────────────────────────────

    overlay.set_mensagem("Restaurando sessão...")

────────────────────────────────────────────────────────────────────────────
INTEGRAÇÃO COM _ThreadSegura (para fechar ao sinal de conclusão)
────────────────────────────────────────────────────────────────────────────

    overlay = LoadingOverlay(self, mensagem="Carregando...")
    overlay.show()
    thread.concluido.connect(overlay.fechar)
    thread.start()

────────────────────────────────────────────────────────────────────────────
REGRAS DE THREAD — NÃO VIOLE
────────────────────────────────────────────────────────────────────────────
• show() e fechar() devem ser chamados na MAIN THREAD.
• fechar() pode ser conectado a Signal de QThread via connect() — o Qt
  despacha automaticamente para a main thread (conexão cross-thread).
• NÃO conecte finished de uma _ThreadSegura a fechar() diretamente se o
  objeto da thread e o overlay tiverem o mesmo parent — use um lambda ou
  slot intermediário para evitar ordem de destruição ambígua.
• Se a thread que dispara fechar() puder ser destruída antes do dispatch,
  use Qt.QueuedConnection explicitamente:
      thread.concluido.connect(overlay.fechar, Qt.QueuedConnection)
"""

from __future__ import annotations

import math

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPropertyAnimation,
    Signal,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers de tema
# ─────────────────────────────────────────────────────────────────────────────

def _cor_tema(chave: str, fallback: str) -> str:
    """Lê uma cor do tema global com fallback seguro."""
    try:
        from CONFIGURA_.gerenciador_tema import tema_global
        return tema_global().cor(chave, fallback)
    except Exception:
        return fallback


# ─────────────────────────────────────────────────────────────────────────────
# Spinner
# ─────────────────────────────────────────────────────────────────────────────

class _Spinner(QWidget):
    """
    Spinner de traços radiais animado via QPainter + QTimer.
    Sem GIF, sem dependência externa além de PySide6.
    """

    _N_TRACOS  = 10      # número de traços radiais
    _R_EXT     = 20      # raio externo em px
    _R_INT     = 11      # raio interno em px
    _ESPESSURA = 3       # largura do traço em px
    _INTERVALO = 70      # ms por frame (~14 fps)

    def __init__(self, cor: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cor   = QColor(cor)
        self._passo = 0
        lado = (self._R_EXT + 3) * 2
        self.setFixedSize(lado, lado)

        self._timer = QTimer(self)
        self._timer.setInterval(self._INTERVALO)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ------------------------------------------------------------------

    def parar(self) -> None:
        """Para a animação — chame antes de destruir o widget."""
        self._timer.stop()

    def _tick(self) -> None:
        self._passo = (self._passo + 1) % self._N_TRACOS
        self.update()

    # ------------------------------------------------------------------

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width()  / 2.0
        cy = self.height() / 2.0
        ang_passo = (2.0 * math.pi) / self._N_TRACOS

        for i in range(self._N_TRACOS):
            # Cabeçote = passo atual (mais opaco); cauda fica cada vez mais transparente
            distancia = (i - self._passo) % self._N_TRACOS
            alpha = int(255 * (1.0 - distancia / self._N_TRACOS))
            alpha = max(20, alpha)   # mínimo para a cauda não sumir completamente

            cor = QColor(self._cor)
            cor.setAlpha(alpha)

            pen = QPen(cor, self._ESPESSURA)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)

            ang = i * ang_passo
            cos_a = math.cos(ang)
            sin_a = math.sin(ang)

            p.drawLine(
                int(cx + self._R_INT * cos_a),
                int(cy + self._R_INT * sin_a),
                int(cx + self._R_EXT * cos_a),
                int(cy + self._R_EXT * sin_a),
            )


# ─────────────────────────────────────────────────────────────────────────────
# Overlay principal
# ─────────────────────────────────────────────────────────────────────────────

class LoadingOverlay(QWidget):
    """
    Overlay filho de uma janela para operações demoradas.

    Bloqueia a interação somente com a janela-alvo e seus filhos. Outras
    janelas da aplicação permanecem independentes.

    Parâmetros
    ----------
    parent      : QWidget cuja janela será coberta (normalmente MainWindow)
    mensagem    : texto exibido abaixo do spinner
    usar_tema   : se True (padrão), lê cores do tema_global(); se False usa os
                  parâmetros cor_* explicitamente
    cor_spinner : cor do spinner quando usar_tema=False
    cor_fundo   : cor de fundo do painel quando usar_tema=False
    cor_texto   : cor do texto quando usar_tema=False
    """

    _mensagem_solicitada = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        mensagem: str = "Aguarde...",
        usar_tema: bool = True,
        cor_spinner: str = "#4ec9b0",
        cor_fundo: str = "#1a1a1a",
        cor_texto: str = "#cccccc",
        *,
        anchor: QWidget | None = None,
    ) -> None:
        alvo = anchor or parent
        if alvo is None:
            raise ValueError("LoadingOverlay precisa de uma janela-pai.")
        if not isinstance(alvo, QWidget):
            raise TypeError("A janela-pai do LoadingOverlay deve ser QWidget.")
        janela = alvo.window() or alvo
        super().__init__(janela)
        self._anchor = janela

        # ── cores — seguem menu_contexto.* (mesmo visual do henContextMenu) ──
        if usar_tema:
            cor_spinner = _cor_tema("interface.destaque",        cor_spinner)
            cor_fundo   = _cor_tema("menu_contexto.fundo",       cor_fundo)
            cor_texto   = _cor_tema("menu_contexto.texto",       cor_texto)

        self._cor_fundo  = cor_fundo
        self._cor_borda  = _cor_tema("menu_contexto.borda", "#2d2d2d") if usar_tema else "#2d2d2d"
        self._cor_backdrop = QColor(0, 0, 0, 175)
        self._fechado    = False
        self._fechando   = False
        self._filtro_ativo = False
        self._animacao_opacidade = None

        # Este widget nunca é uma janela top-level; a própria relação pai-filho
        # garante que ele não crie outra entrada na barra de tarefas.
        self.setObjectName("loadingOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._efeito_opacidade = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._efeito_opacidade)
        self._mensagem_solicitada.connect(self._aplicar_mensagem)

        # ── cartão central sobre um fundo que cobre a janela inteira ──────
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(0, 0, 0, 0)

        self._card = QWidget(self)
        self._card.setObjectName("loadingOverlayCard")
        self._card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._card.setFixedSize(230, 148)
        self._card.setStyleSheet(
            "QWidget#loadingOverlayCard {"
            f"background-color: {self._cor_fundo};"
            f"border: 1px solid {self._cor_borda};"
            "border-radius: 10px;"
            "}"
        )
        card_layout = QVBoxLayout(self._card)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.setSpacing(14)
        card_layout.setContentsMargins(28, 20, 28, 20)

        self._spinner = _Spinner(cor_spinner, self._card)
        card_layout.addWidget(
            self._spinner, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self._label = QLabel(mensagem, self._card)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(180)
        self._label.setStyleSheet(
            f"color: {cor_texto}; font-size: 12px; background: transparent;"
        )
        card_layout.addWidget(self._label)
        layout.addWidget(
            self._card, alignment=Qt.AlignmentFlag.AlignCenter
        )
        self.setGeometry(0, 0, max(1, janela.width()), max(1, janela.height()))

    # ── API pública ───────────────────────────────────────────────────────

    def set_mensagem(self, texto: str) -> None:
        """Atualiza o texto, despachando com segurança para a thread da UI."""
        self._mensagem_solicitada.emit(str(texto))

    def _aplicar_mensagem(self, texto: str) -> None:
        self._label.setText(texto)
        self._label.repaint()
        self.repaint()

    def vincular_janela(self, nova_janela: QWidget) -> None:
        """Move o overlay para outra janela e cobre sua área cliente."""
        if self._fechado:
            raise RuntimeError("Não é possível transferir um overlay já fechado.")
        if not isinstance(nova_janela, QWidget):
            raise TypeError("A nova janela do overlay deve ser QWidget.")

        janela = nova_janela.window() or nova_janela
        self._remover_filtro_eventos()
        self.hide()
        if self.parentWidget() is not janela:
            self.setParent(janela)
        self._anchor = janela
        self._efeito_opacidade.setOpacity(1.0)
        self._ajustar_geometria()
        self.show()
        self.raise_()
        self._label.repaint()
        self.repaint()

    def set_ancora(self, ancora: QWidget | None) -> None:
        """Compatibilidade com chamadas antigas; use vincular_janela()."""
        if ancora is not None:
            self.vincular_janela(ancora)

    def fechar(self) -> None:
        """
        Fecha o overlay.

        Idempotente — chamadas repetidas são ignoradas.
        """
        if self._fechado:
            return
        self._fechado = True
        self._fechando = False
        if self._animacao_opacidade is not None:
            self._animacao_opacidade.stop()
            self._animacao_opacidade = None
        self._remover_filtro_eventos()
        self._spinner.parar()
        super().close()

    def fechar_suave(self, duracao_ms: int = 180) -> None:
        """Encerra com fade curto, mantendo o bloqueio até o último frame."""
        if self._fechado or self._fechando:
            return
        if not self.isVisible() or duracao_ms <= 0:
            self.fechar()
            return
        self._fechando = True
        animacao = QPropertyAnimation(self._efeito_opacidade, b"opacity", self)
        animacao.setDuration(int(duracao_ms))
        animacao.setStartValue(
            max(0.0, float(self._efeito_opacidade.opacity()))
        )
        animacao.setEndValue(0.0)
        animacao.setEasingCurve(QEasingCurve.Type.OutCubic)
        animacao.finished.connect(self.fechar)
        self._animacao_opacidade = animacao
        animacao.start()

    def _instalar_filtro_eventos(self) -> None:
        app = QApplication.instance()
        if self._filtro_ativo:
            return
        ancora = self._janela_ancora()
        if ancora is not None:
            ancora.installEventFilter(self)
        if app is not None:
            app.installEventFilter(self)
        self._filtro_ativo = ancora is not None or app is not None

    def _remover_filtro_eventos(self) -> None:
        app = QApplication.instance()
        if app is not None and self._filtro_ativo:
            app.removeEventFilter(self)
        ancora = self._janela_ancora()
        if ancora is not None and self._filtro_ativo:
            ancora.removeEventFilter(self)
        self._filtro_ativo = False

    def _pertence_ao_overlay(self, objeto) -> bool:
        atual = objeto
        while atual is not None:
            if atual is self:
                return True
            try:
                atual = atual.parent()
            except RuntimeError:
                return False
        return False

    def _pertence_a_janela_ancora(self, objeto) -> bool:
        ancora = self._janela_ancora()
        atual = objeto
        while atual is not None:
            if atual is ancora:
                return True
            try:
                atual = atual.parent()
            except RuntimeError:
                return False
        return False

    def eventFilter(self, objeto, evento) -> bool:  # noqa: N802
        """Redimensiona o filho e bloqueia input só na janela coberta."""
        tipos_geometria = {
            QEvent.Type.Move,
            QEvent.Type.Resize,
            QEvent.Type.WindowStateChange,
            QEvent.Type.Show,
        }
        if (
            self._filtro_ativo
            and objeto is self._janela_ancora()
            and evento.type() in tipos_geometria
        ):
            self._ajustar_geometria()
            if evento.type() == QEvent.Type.Show and self.isVisible():
                self.raise_()

        tipos_bloqueados = {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.Wheel,
            QEvent.Type.KeyPress,
            QEvent.Type.Shortcut,
        }
        if (
            self._filtro_ativo
            and not self._fechado
            and evento.type() in tipos_bloqueados
            and self._pertence_a_janela_ancora(objeto)
            and not self._pertence_ao_overlay(objeto)
        ):
            evento.accept()
            return True
        return False

    # ── eventos ───────────────────────────────────────────────────────────

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """Engole Esc e Enter para não fechar o overlay acidentalmente."""
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        """Impede o fechamento direto, fora da API fechar()."""
        if not self._fechado:
            event.ignore()
            return
        self._remover_filtro_eventos()
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        """Cobre a janela-pai e instala a proteção de input local."""
        self._ajustar_geometria()
        self._instalar_filtro_eventos()
        super().showEvent(event)

    def _janela_ancora(self):
        ancora = self._anchor or self.parentWidget()
        if ancora is None:
            app = QApplication.instance()
            ancora = app.activeWindow() if app is not None else None
        if ancora is None or ancora is self:
            return None
        try:
            return ancora.window()
        except RuntimeError:
            return None

    def _ajustar_geometria(self) -> None:
        """Redimensiona o filho para cobrir toda a área da janela-pai."""
        janela = self._janela_ancora()
        if janela is None:
            return
        self.setGeometry(
            0,
            0,
            max(1, janela.width()),
            max(1, janela.height()),
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        """Pinta o fundo escuro translúcido em toda a área coberta."""
        p = QPainter(self)
        p.fillRect(self.rect(), self._cor_backdrop)
