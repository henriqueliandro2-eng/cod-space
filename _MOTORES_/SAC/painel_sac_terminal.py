# _MOTORES_/SAC/painel_sac_terminal.py
from CONFIGURA_ import (VERDE, COR_GRAFO_NO_BG, COR_GRAFO_NO_BORDA, COR_GRAFO_SETA, COR_GRAFO_FUNDO, COR_GRAFO_LABEL, FONTE_MONO)
"""
Painel do SAC que abre como aba dedicada no terminal.
Abas: Grafo | Árvore | Alertas | Documentos | Instruções
"""

from pathlib import Path
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTabWidget, QPlainTextEdit, QSizePolicy,
    QGraphicsScene, QGraphicsView, QGraphicsRectItem, QGraphicsLineItem,
)
from PySide6.QtCore import Qt, QRectF, QPointF, QTimer
from PySide6.QtGui import QColor, QPen, QBrush, QFont, QPainter
import json
from LOG_.log import log
from .sac_aba_instrucoes import AbaInstrucoes
_ARQ = "painel_sac_terminal.py"

_CSS = """
QWidget {
    background: #0a0a0a;
    color: #888888;
    font-family: 'Segoe UI', sans-serif;
    font-size: 10px;
}
QTabWidget::pane { border: none; background: #0a0a0a; }
QTabBar::tab {
    background: #0a0a0a;
    color: #555555;
    padding: 4px 12px;
    border: none;
    font-size: 10px;
}
QTabBar::tab:selected { color: #4ec994; border-bottom: 1px solid #4ec994; }
QTabBar::tab:hover { color: #888888; }
QPlainTextEdit {
    background: #050505;
    color: #7ec8a0;
    border: none;
    font-family: '{FONTE_MONO}', 'Consolas', monospace;
    font-size: 10px;
    selection-background-color: #1a3a1a;
}
QPushButton {
    background: #111111;
    color: #c9d1d9;
    border: 1px solid #2a2a2a;
    border-radius: 3px;
    padding: 3px 8px;
    font-size: 10px;
}
QPushButton:hover { background: #1a1a1a; border-color: #4ec994; color: #4ec994; }
QLabel#titulo { color: #4ec994; font-size: 10px; font-weight: bold; }
QLabel#sub    { color: #444444; font-size: 10px; }
QGraphicsView { background: #050505; border: none; }
"""

_COR_NO       = QColor(COR_GRAFO_NO_BG)
_COR_NO_BORDA = QColor(COR_GRAFO_NO_BORDA)
_COR_NO_TEXTO = QColor(VERDE)
_COR_SETA     = QColor(COR_GRAFO_SETA)

# ══════════════════════════════════════════════════════════════════════════════
# Grafo visual (auto-contido para não criar dependência circular)
# ══════════════════════════════════════════════════════════════════════════════

class _Grafo(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._grafo_path: Path | None = None

    def definir_path(self, pasta: Path):
        self._grafo_path = pasta / "_dados_" / "grafo.json"

    def atualizar(self):
        self._scene.clear()
        if not self._grafo_path or not self._grafo_path.exists():
            self._vazio("grafo.json não encontrado")

            return

        try:
            dados   = json.loads(self._grafo_path.read_text(encoding="utf-8"))
            nos     = dados.get("nos", [])
            arestas = dados.get("arestas", [])
            if not nos:
                self._vazio("Nenhum arquivo indexado")

                return

            self._desenhar(nos, arestas)
        except Exception as e:
            self._vazio(f"Erro: {e}")

    def _vazio(self, texto: str):
        lbl = self._scene.addText(texto)
        lbl.setDefaultTextColor(QColor(COR_GRAFO_LABEL))
        lbl.setFont(QFont("Segoe UI", 9))

    def _desenhar(self, nos, arestas):
        W, H, EH, EV, COLS = 130, 32, 45, 55, 4
        pos: dict[str, QPointF] = {}

        for i, no in enumerate(nos):
            c, r = i % COLS, i // COLS
            x, y = c * (W + EH), r * (H + EV)
            pos[no["id"]] = QPointF(x + W / 2, y + H / 2)

            rect = QGraphicsRectItem(QRectF(x, y, W, H))
            rect.setBrush(QBrush(_COR_NO))
            rect.setPen(QPen(_COR_NO_BORDA, 1))
            self._scene.addItem(rect)

            label = no.get("label", no["id"])
            if len(label) > 18:
                label = label[:16] + "…"
            t = self._scene.addText(label)
            t.setDefaultTextColor(_COR_NO_TEXTO)
            t.setFont(QFont(FONTE_MONO, 8))
            tw = t.boundingRect().width()
            t.setPos(x + (W - tw) / 2, y + 4)

            info = f"{no.get('linhas', 0)}L · {no.get('funcoes', 0)}fn"
            t2 = self._scene.addText(info)
            t2.setDefaultTextColor(QColor(COR_GRAFO_SETA))
            t2.setFont(QFont(FONTE_MONO, 7))
            tw2 = t2.boundingRect().width()
            t2.setPos(x + (W - tw2) / 2, y + 18)

        for ar in arestas:
            o, d = ar.get("origem"), ar.get("destino")
            if o in pos and d in pos:
                p1, p2 = pos[o], pos[d]
                ln = QGraphicsLineItem(p1.x(), p1.y(), p2.x(), p2.y())
                ln.setPen(QPen(_COR_SETA, 1, Qt.DashLine))
                self._scene.addItem(ln)

        self.fitInView(self._scene.itemsBoundingRect(), Qt.KeepAspectRatio)

    def wheelEvent(self, event):
        f = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)

# ══════════════════════════════════════════════════════════════════════════════
# Painel principal
# ══════════════════════════════════════════════════════════════════════════════

class PainelSACTerminal(QWidget):
    """
    Aba dedicada do SAC no terminal.
    Instanciada pela janela principal ao receber o sinal de abertura do painel.
    """

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac
        self.setStyleSheet(_CSS)
        self._construir()
        self.atualizar()
        log.ok(_ARQ, "__init__", "PainelSACTerminal aberto")

    def _construir(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── cabeçalho ─────────────────────────────────────────────────
        cabecalho = QWidget()
        cabecalho.setFixedHeight(26)
        cabecalho.setStyleSheet("background:#050505; border-bottom:1px solid #1a1a1a;")
        hl = QHBoxLayout(cabecalho)
        hl.setContentsMargins(8, 0, 8, 0)
        hl.setSpacing(8)

        lbl = QLabel("◈  SAC — Sistema de Análise e Conhecimento")
        lbl.setObjectName("titulo")
        hl.addWidget(lbl)
        hl.addStretch()

        from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
        self._btn_atualizar = QPushButton("Atualizar")
        self._btn_atualizar.setIcon(icone_tema("mdi.refresh"))
        self._btn_atualizar.clicked.connect(self.atualizar)
        hl.addWidget(self._btn_atualizar)

        self._btn_copiar = QPushButton("Copiar")
        self._btn_copiar.setIcon(icone_tema("mdi.content-copy"))
        self._btn_copiar.setToolTip(
            "Copiar o conteúdo da aba atual; o grafo é copiado como imagem."
        )
        self._btn_copiar.clicked.connect(self._copiar_aba_atual)
        hl.addWidget(self._btn_copiar)
        self._timer_copiar = QTimer(self)
        self._timer_copiar.setSingleShot(True)
        self._timer_copiar.timeout.connect(
            lambda: self._btn_copiar.setText("Copiar")
        )

        lay.addWidget(cabecalho)

        # ── abas ──────────────────────────────────────────────────────
        self._abas = QTabWidget()
        self._abas.setDocumentMode(True)

        self._grafo        = _Grafo()
        self._arvore       = self._criar_texto()
        self._alertas      = self._criar_texto()
        self._docs         = self._criar_texto()
        self._instrucoes   = AbaInstrucoes()

        self._abas.addTab(self._grafo,      icone_tema("mdi.graph"),          "Grafo")
        self._abas.addTab(self._arvore,     icone_tema("mdi.file-tree"),      "Árvore")
        self._abas.addTab(self._alertas,    icone_tema("mdi.alert"),          "Alertas")
        self._abas.addTab(self._docs,       icone_tema("mdi.file-document"),  "Documentos")
        self._abas.addTab(self._instrucoes, icone_tema("mdi.help-circle"),    "Instruções")

        lay.addWidget(self._abas)

    def _copiar_aba_atual(self):
        widget = self._abas.currentWidget()
        clipboard = QApplication.clipboard()

        try:
            if widget is self._grafo:
                imagem = self._grafo.viewport().grab().toImage()
                if imagem.isNull():
                    raise RuntimeError("O grafo ainda não pode ser copiado.")
                clipboard.setImage(imagem)
                tipo = "imagem"
            else:
                if widget is self._instrucoes:
                    texto = self._instrucoes.texto_para_copiar()
                else:
                    texto = widget.toPlainText()
                clipboard.setText(texto)
                tipo = "texto"

            self._btn_copiar.setText("Copiado")
            self._timer_copiar.start(1200)
            log.ok(_ARQ, "_copiar_aba_atual", f"conteúdo copiado como {tipo}")
        except Exception as exc:
            self._btn_copiar.setText("Falha ao copiar")
            self._timer_copiar.start(1800)
            log.erro(_ARQ, "_copiar_aba_atual", str(exc))

    def _criar_texto(self) -> QPlainTextEdit:
        w = QPlainTextEdit()
        w.setReadOnly(True)
        w.setLineWrapMode(QPlainTextEdit.NoWrap)

        return w

    def atualizar(self):
        if not self._sac:

            return

        pasta_sac = self._sac._conhecimento.pasta_sac

        # Grafo
        if pasta_sac:
            self._grafo.definir_path(pasta_sac)
            self._grafo.atualizar()

        if not pasta_sac or not pasta_sac.exists():
            msg = "Pasta .hen/sac/ ainda não gerada — clique em 'Analisar projeto'."
            self._arvore.setPlainText(msg)
            self._alertas.setPlainText(msg)
            self._docs.setPlainText(msg)

            return

        # Árvore — consolidada dentro de arquitetura.md (seção "## Árvore do Projeto")
        self._carregar_arvore(pasta_sac / "_dados_" / "arquitetura.md")
        self._ler_md(pasta_sac / "_dados_" / "alertas.md", self._alertas, "alertas.md não encontrado.")

        # Documentos — todos os .md concatenados
        mds = sorted(pasta_sac.glob("*.md"))
        if mds:
            partes = []
            for f in mds:
                sep = "=" * 60
                partes.append(f"{sep}\n📄 {f.name}\n{sep}\n")
                try:
                    partes.append(f.read_text(encoding="utf-8"))
                except Exception as e:
                    partes.append(f"(erro ao ler: {e})")
                partes.append("")
            self._docs.setPlainText("\n".join(partes))
        else:
            self._docs.setPlainText("Nenhum documento gerado ainda.")

        log.info(_ARQ, "atualizar", f"painel SAC atualizado — {len(mds)} documentos")

    def _carregar_arvore(self, path: Path):
        """Extrai a seção '## Árvore do Projeto' de dentro de arquitetura.md."""
        if not path.exists():
            self._arvore.setPlainText("arquitetura.md não encontrado.")

            return

        try:
            texto = path.read_text(encoding="utf-8")
        except Exception as e:
            self._arvore.setPlainText(f"Erro ao ler arquitetura.md: {e}")

            return

        marcador = "## Árvore do Projeto"
        idx = texto.find(marcador)
        if idx == -1:
            self._arvore.setPlainText("Seção 'Árvore do Projeto' não encontrada em arquitetura.md.")

            return

        trecho = texto[idx + len(marcador):]
        # a seção termina no próximo cabeçalho "## " (nível 2) ou no fim do arquivo
        fim = trecho.find("\n## ")
        if fim != -1:
            trecho = trecho[:fim]

        self._arvore.setPlainText(trecho.strip() or "Árvore vazia.")

    def _ler_md(self, path: Path, widget: QPlainTextEdit, fallback: str):
        if path.exists():
            try:
                widget.setPlainText(path.read_text(encoding="utf-8"))
            except Exception as e:
                widget.setPlainText(f"Erro ao ler {path.name}: {e}")
        else:
            widget.setPlainText(fallback)


# Compatibilidade com a integração antiga da janela principal.
PainelNucleoTerminal = PainelSACTerminal
