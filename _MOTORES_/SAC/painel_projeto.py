# _MOTORES_/SAC/painel_projeto.py
from CONFIGURA_ import (VERDE, COR_GRAFO_NO_BG, COR_GRAFO_NO_BORDA, COR_GRAFO_SETA, COR_GRAFO_FUNDO, COR_GRAFO_LABEL, FONTE_MONO)

import contextlib
import io
from pathlib import Path
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton, QFrame,
    QGraphicsScene, QGraphicsView, QGraphicsRectItem,
    QGraphicsLineItem, QGraphicsTextItem, QScrollArea, QSizePolicy,QHBoxLayout
)
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, Signal
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from PySide6.QtGui import QColor, QPen, QBrush, QFont, QPainter
from .sac_documentador import DocumentarThread
from COMPARTILHADO_.ajuda import criar_botao_ajuda
from LOG_.log import log
from LOG_.log_print import log_print
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from PySide6.QtCore import QSize                 # já importado QThread — adicionar QSize
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_ import COR_BOTAO_PADRAO_FUNDO, COR_BOTAO_PADRAO_TEXTO, COR_BTN_ICONE_BG_qta
_ARQ = "painel_projeto.py"

def _construir_css() -> str: # lê cores do tema ativo — chamada a cada atualizar_tema()
    _t      = tema_global()
    fundo   = _t.cor("interface.fundo",             "#0a0a0a")
    texto   = _t.cor("interface.texto_fraco",        "#888888")
    dest    = _t.cor("interface.icone",              "#4ec994")
    btn_bg  = _t.cor("interface.botao_padrao_fundo", COR_BOTAO_PADRAO_FUNDO)
    btn_txt = _t.cor("interface.botao_padrao_texto", COR_BOTAO_PADRAO_TEXTO)
    btn_hov = _t.cor("interface.fundo_item_hover",   "#1a1a1a")
    borda   = _t.cor("interface.borda",              "#2a2a2a")

    return f"""

QWidget {{
    background: {fundo};
    color: {texto};
    font-size: 10px;
}}
QLabel#secao {{ color: {dest}; font-size: 10px; font-weight: bold; }}
QLabel#status {{ color: #555555; font-size: 10px; }}
QLabel#status_ok {{ color: {dest}; font-size: 10px; }}
QLabel#status_alerta {{ color: #e8a44a; font-size: 10px; }}
QLabel#status_rodando {{ color: #5a9fd4; font-size: 10px; }}
QLabel#info {{ color: #666666; font-size: 10px; }}
QPushButton {{
    background: {btn_bg};
    color: {btn_txt};
    border: 1px solid {borda};
    border-radius: 3px;
    padding: 4px 8px;
    font-size: 10px;
    text-align: left;
}}
QPushButton:hover {{ background: {btn_hov}; border-color: {dest}; color: {dest}; }}
QPushButton:disabled {{ color: #333333; border-color: #1a1a1a; }}
QFrame#sep {{ color: {borda}; background: {borda}; max-height: 1px; }}
QGraphicsView {{
    background: {fundo};
    border: none;
}}
"""

# ── Cores do grafo (classe mantida para uso futuro) ───────────────────────────
_COR_NO       = QColor(COR_GRAFO_NO_BG)
_COR_NO_BORDA = QColor(COR_GRAFO_NO_BORDA)
_COR_NO_TEXTO = QColor(VERDE)
_COR_SETA     = QColor(COR_GRAFO_SETA)
_COR_FUNDO    = QColor(COR_GRAFO_FUNDO)

# ══════════════════════════════════════════════════════════════════════════════
# Threads para operações longas sem travar a UI
# ══════════════════════════════════════════════════════════════════════════════

# VIRA:
class _FormataThread(_ThreadSegura):
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, projeto_path: Path, parent=None):
        super().__init__(parent)
        self._projeto_path = projeto_path

    def run(self):
        buf = io.StringIO()
        try:
            from .formatar_codigo import analisar_projeto
            with contextlib.redirect_stdout(buf):
                analisar_projeto(self._projeto_path)
            self.concluido.emit(buf.getvalue())
        except Exception as e:
            self.erro.emit(str(e))

class _CabecalhosThread(_ThreadSegura):
    concluido = Signal(int, int, int)
    erro      = Signal(str)

    def __init__(self, projeto_path: Path, parent=None):
        super().__init__(parent)
        self._projeto_path = projeto_path

    def run(self):
        try:
            from .formatar_codigo import atualizar_cabecalhos
            total, atualizados, erros = atualizar_cabecalhos(
                self._projeto_path
            )
            for detalhe in erros:
                log.erro(_ARQ, "atualizar_cabecalhos", detalhe)
            self.concluido.emit(total, atualizados, len(erros))
        except Exception as exc:
            self.erro.emit(str(exc))

class _DocstringsThread(_ThreadSegura):
    progresso = Signal(str)
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def run(self):
        from .sac_gerador_docstrings import GeradorDocstrings
        gerador = GeradorDocstrings(self._sac)
        gerador.progresso.connect(self.progresso)
        gerador.concluido.connect(self.concluido)
        gerador.erro.connect(self.erro)
        gerador.gerar()


class _ReadmeThread(_ThreadSegura):
    """IMP-E: gera README_GITHUB.md via gerar_readme_github()."""
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def run(self):
        try:
            from .sac_documentador import DocumentadorProjeto
            conhecimento = self._sac._conhecimento
            raiz         = conhecimento.raiz
            pasta_sac = conhecimento.pasta_sac
            pasta_dados  = conhecimento.pasta_dados
            doc          = DocumentadorProjeto(self._sac)
            indice       = doc._carregar_json(pasta_dados / "indice.json")
            modulos      = doc._carregar_json(pasta_dados / "modulos.json")
            resultado    = doc.gerar_readme_github(raiz, indice, modulos)
            if resultado:
                self.concluido.emit(resultado)
            else:
                self.erro.emit("IA não retornou conteúdo para o README")
        except Exception as exc:
            self.erro.emit(str(exc))


class _SiteThread(_ThreadSegura):
    """IMP-F: gera ESTRUTURA_SITE.txt via gerar_estrutura_site()."""
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def run(self):
        try:
            from .sac_documentador import DocumentadorProjeto
            conhecimento = self._sac._conhecimento
            raiz         = conhecimento.raiz
            pasta_sac = conhecimento.pasta_sac
            pasta_dados  = conhecimento.pasta_dados
            doc          = DocumentadorProjeto(self._sac)
            indice       = doc._carregar_json(pasta_dados / "indice.json")
            modulos      = doc._carregar_json(pasta_dados / "modulos.json")
            resultado    = doc.gerar_estrutura_site(raiz, indice, modulos)
            if resultado:
                self.concluido.emit(resultado)
            else:
                self.erro.emit("IA não retornou conteúdo para a estrutura do site")
        except Exception as exc:
            self.erro.emit(str(exc))


class _PerformanceThread(_ThreadSegura):
    """Atualiza _DOC_PERFORMANCE.txt com base nas NOTAS da sessão."""
    concluido = Signal(str)
    erro      = Signal(str)

    def __init__(self, sac, parent=None):
        super().__init__(parent)
        self._sac = sac

    def run(self):
        try:
            from .sac_documentador import DocumentadorProjeto
            conhecimento = self._sac._conhecimento
            raiz         = conhecimento.raiz
            pasta_sac = conhecimento.pasta_sac
            doc          = DocumentadorProjeto(self._sac)
            resultado    = doc.gerar_performance(raiz, pasta_sac)
            if resultado:
                self.concluido.emit(resultado)
            else:
                self.erro.emit("Nenhuma informação de performance encontrada nas notas")
        except Exception as exc:
            self.erro.emit(str(exc))


# ══════════════════════════════════════════════════════════════════════════════
# Visualizador de grafo — preservado para uso futuro, não exibido como tab
# ══════════════════════════════════════════════════════════════════════════════

class _VisualizadorGrafo(QGraphicsView):
    """
    Desenha o grafo de dependências do projeto usando QGraphicsScene.
    Lê diretamente do grafo.json gerado pelo SAC.
    Não exibido como aba — a arquitetura está em .hen/sac/_dados_/arquitetura.md.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._grafo_path: Path | None = None

    def definir_path(self, pasta_sac: Path):
        self._grafo_path = pasta_sac / "_dados_" / "grafo.json"

    def atualizar(self):
        import json
        self._scene.clear()
        if not self._grafo_path or not self._grafo_path.exists():
            self._mostrar_vazio("Grafo não disponível")

            return

        try:
            dados   = json.loads(self._grafo_path.read_text(encoding="utf-8"))
            nos     = dados.get("nos", [])
            arestas = dados.get("arestas", [])
            if not nos:
                self._mostrar_vazio("Nenhum arquivo indexado ainda")

                return

            self._desenhar(nos, arestas)
        except Exception as e:
            self._mostrar_vazio(f"Erro ao ler grafo: {e}")

    def _mostrar_vazio(self, texto: str):
        lbl = self._scene.addText(texto)
        lbl.setDefaultTextColor(QColor(COR_GRAFO_LABEL))
        lbl.setFont(QFont("Segoe UI", 9))

    def _desenhar(self, nos: list, arestas: list):
        LARGURA_NO = 120
        ALTURA_NO  = 30
        ESPACO_H   = 40
        ESPACO_V   = 50
        COLUNAS    = 3

        posicoes: dict[str, QPointF] = {}

        for i, no in enumerate(nos):
            col = i % COLUNAS
            row = i // COLUNAS
            x   = col * (LARGURA_NO + ESPACO_H)
            y   = row * (ALTURA_NO + ESPACO_V)
            posicoes[no["id"]] = QPointF(x + LARGURA_NO / 2, y + ALTURA_NO / 2)

            rect = QGraphicsRectItem(QRectF(x, y, LARGURA_NO, ALTURA_NO))
            rect.setBrush(QBrush(_COR_NO))
            rect.setPen(QPen(_COR_NO_BORDA, 1))
            self._scene.addItem(rect)

            label = no.get("label", no["id"])
            if len(label) > 16:
                label = label[:14] + "…"
            txt = self._scene.addText(label)
            txt.setDefaultTextColor(_COR_NO_TEXTO)
            txt.setFont(QFont(FONTE_MONO, 8))
            tw  = txt.boundingRect().width()
            txt.setPos(x + (LARGURA_NO - tw) / 2, y + 5)

            info  = f"{no.get('linhas', 0)}L · {no.get('funcoes', 0)}fn"
            txt2  = self._scene.addText(info)
            txt2.setDefaultTextColor(QColor(COR_GRAFO_SETA))
            txt2.setFont(QFont(FONTE_MONO, 7))
            tw2   = txt2.boundingRect().width()
            txt2.setPos(x + (LARGURA_NO - tw2) / 2, y + 17)

        for aresta in arestas:
            origem  = aresta.get("origem")
            destino = aresta.get("destino")
            if origem in posicoes and destino in posicoes:
                p1    = posicoes[origem]
                p2    = posicoes[destino]
                linha = QGraphicsLineItem(p1.x(), p1.y(), p2.x(), p2.y())
                linha.setPen(QPen(_COR_SETA, 1, Qt.DashLine))
                self._scene.addItem(linha)

        self.fitInView(self._scene.itemsBoundingRect(), Qt.KeepAspectRatio)

    def wheelEvent(self, event):
        fator = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(fator, fator)

# ══════════════════════════════════════════════════════════════════════════════
# Painel de status (conteúdo principal)
# ══════════════════════════════════════════════════════════════════════════════

class _AbaStatus(QWidget): # ⚠️ função grande (84 linhas)
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4)

        canto = _CantoWidget()
        canto.setFixedHeight(24)

        def _estilo_btn_id(obj_name: str) -> str:

            return f"""

                QPushButton#{obj_name} {{
                    background: transparent;
                    border: none;
                }}
                QPushButton#{obj_name}:hover {{
                    background: {COR_BTN_ICONE_BG_qta};
                }}
            """

        self._btn_diario = QPushButton("Fzr")
        self._btn_diario.setObjectName("ttw_btn_Fzr")
        self._btn_diario.setIcon(icone_tema("mdi6.text-box-edit-outline"))
        self._btn_diario.setStyleSheet(_estilo_btn_id("ttw_btn_Fzr"))
        self._btn_diario.setIconSize(QSize(16, 16))
        self._btn_diario.setToolTip("Notas do projeto")
        self._btn_diario.setFixedSize(24, 24)

        self._btn_readme = QPushButton()
        self._btn_readme.setObjectName("ttw_btn_readme")
        self._btn_readme.setIcon(icone_tema("mdi.file-document-outline"))
        self._btn_readme.setStyleSheet(_estilo_btn_id("ttw_btn_readme"))
        self._btn_readme.setIconSize(QSize(16, 16))
        self._btn_readme.setToolTip("Gerar README GitHub")
        self._btn_readme.setFixedSize(24, 24)
        self._btn_readme.setEnabled(False)

        self._btn_site = QPushButton()
        self._btn_site.setObjectName("ttw_btn_site")
        self._btn_site.setIcon(icone_tema("mdi.web"))
        self._btn_site.setStyleSheet(_estilo_btn_id("ttw_btn_site"))
        self._btn_site.setIconSize(QSize(16, 16))
        self._btn_site.setToolTip("Gerar Estrutura do Site")
        self._btn_site.setFixedSize(24, 24)
        self._btn_site.setEnabled(False)

        self._btn_limpar_temp = QPushButton()
        self._btn_limpar_temp.setObjectName("ttw_btn_limpar")
        self._btn_limpar_temp.setIcon(icone_tema("mdi.delete-sweep-outline"))
        self._btn_limpar_temp.setStyleSheet(_estilo_btn_id("ttw_btn_limpar"))
        self._btn_limpar_temp.setIconSize(QSize(16, 16))
        self._btn_limpar_temp.setToolTip("Limpar arquivos temporários")
        self._btn_limpar_temp.setFixedSize(24, 24)
        self._btn_limpar_temp.setEnabled(False)

        self._btn_performance = QPushButton()
        self._btn_performance.setObjectName("ttw_btn_performance")
        self._btn_performance.setIcon(icone_tema("mdi.speedometer"))
        self._btn_performance.setStyleSheet(_estilo_btn_id("ttw_btn_performance"))
        self._btn_performance.setIconSize(QSize(16, 16))
        self._btn_performance.setToolTip("Atualizar Log de Performance")
        self._btn_performance.setFixedSize(24, 24)
        self._btn_performance.setEnabled(False)

        # Linha de cabeçalho: ações rápidas (ícones) à esquerda + ajuda à direita
        lay_topo = QHBoxLayout()
        lay_topo.setContentsMargins(0, 0, 0, 0)
        lay_topo.setSpacing(2)
        lay_topo.addWidget(self._btn_diario)
        lay_topo.addWidget(self._btn_readme)
        lay_topo.addWidget(self._btn_site)
        lay_topo.addWidget(self._btn_performance)
        lay_topo.addWidget(self._btn_limpar_temp)
        lay_topo.addStretch()
        self._btn_ajuda = criar_botao_ajuda(
            "<h2>SAC</h2><p>Analisa a estrutura do projeto sem IA, "
            "mantém contexto local e gera documentação quando solicitado.</p>",
            titulo="Como usar o SAC",
            tooltip="Como usar o SAC",
            parent=self,
        )
        lay_topo.addWidget(self._btn_ajuda)
        lay.addLayout(lay_topo)

        canto.setFixedWidth(210)    # botões × 24 px + espaçamento
        #self.setCornerWidget(canto, Qt.TopRightCorner)

        self._lbl_status = QLabel("Aguardando projeto...")
        self._lbl_status.setObjectName("status")
        lay.addWidget(self._lbl_status)

        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFrameShape(QFrame.HLine)
        sep.setMaximumHeight(1)
        lay.addWidget(sep)

        self._btn_analisar = QPushButton("Analisar projeto")
        self._btn_analisar.setIcon(icone_tema("mdi6.text-box-edit-outline"))
        self._btn_analisar.setIconSize(QSize(14, 14))
        self._btn_analisar.setEnabled(False)
        lay.addWidget(self._btn_analisar)

        self._btn_cabecalhos = QPushButton("Atualizar cabeçalhos")
        self._btn_cabecalhos.setIcon(icone_tema("mdi.file-edit-outline"))
        self._btn_cabecalhos.setIconSize(QSize(14, 14))
        self._btn_cabecalhos.setToolTip(
            "Inclui # nome/caminho em .py, .txt e formatos compatíveis com #."
        )
        self._btn_cabecalhos.setEnabled(False)
        lay.addWidget(self._btn_cabecalhos)

        self._btn_formatar = QPushButton("Formatar código")
        self._btn_formatar.setIcon(icone_tema("mdi.code-braces"))
        self._btn_formatar.setIconSize(QSize(14, 14))
        self._btn_formatar.setEnabled(False)
        ...
        lay.addWidget(self._btn_formatar)

        self._btn_docstrings = QPushButton("Gerar Docstrings")
        self._btn_docstrings.setIcon(icone_tema("mdi.text-box-plus-outline"))
        self._btn_docstrings.setIconSize(QSize(14, 14))
        self._btn_docstrings.setEnabled(False)
        ...
        lay.addWidget(self._btn_docstrings)

        self._btn_documentar = QPushButton("Documentar Projeto")
        self._btn_documentar.setIcon(icone_tema("mdi.book-open-variant"))
        self._btn_documentar.setIconSize(QSize(14, 14))
        self._btn_documentar.setEnabled(False)
        ...
        lay.addWidget(self._btn_documentar)

        self._btn_terminal = QPushButton("Ver no Terminal")
        self._btn_terminal.setIcon(icone_tema("mdi.console"))
        self._btn_terminal.setIconSize(QSize(14, 14))
        self._btn_terminal.setEnabled(False)
        lay.addWidget(self._btn_terminal)

        sep2 = QFrame()
        sep2.setObjectName("sep")
        sep2.setFrameShape(QFrame.HLine)
        sep2.setMaximumHeight(1)
        lay.addWidget(sep2)

        self._lbl_funcoes = QLabel("")
        self._lbl_funcoes.setObjectName("info")
        lay.addWidget(self._lbl_funcoes)

        self._lbl_classes = QLabel("")
        self._lbl_classes.setObjectName("info")
        lay.addWidget(self._lbl_classes)

        self._lbl_importacoes = QLabel("")
        self._lbl_importacoes.setObjectName("info")
        lay.addWidget(self._lbl_importacoes)

        self._lbl_alertas = QLabel("")
        self._lbl_alertas.setObjectName("info")
        lay.addWidget(self._lbl_alertas)

        self._lbl_linhas = QLabel("")
        self._lbl_linhas.setObjectName("info")
        lay.addWidget(self._lbl_linhas)

        # ── Spinner ───────────────────────────────────────────────
        self._spinner_frames = ["⠋","⠙","⠹","⠸","⠼","⠴","⠦","⠧","⠇","⠏"]
        self._spinner_idx    = 0
        self._spinner_texto  = ""
        self._timer_spinner  = QTimer(self)
        self._timer_spinner.setInterval(100)
        self._timer_spinner.timeout.connect(self._tick_spinner)

        lay.addStretch()

    def set_status(self, texto: str, obj_name: str):
        self._lbl_status.setText(texto)
        self._lbl_status.setObjectName(obj_name)
        self._lbl_status.style().unpolish(self._lbl_status)
        self._lbl_status.style().polish(self._lbl_status)

    def set_info(self, funcoes: int, classes: int = 0, importacoes: int = 0, alertas: int = 0, linhas: int = 0):
        self._lbl_funcoes.setText(f"Funções: {funcoes}")
        self._lbl_classes.setText(f"Classes: {classes}")
        self._lbl_importacoes.setText(f"Importações: {importacoes}")
        self._lbl_alertas.setText(f"Alertas: {alertas}")
        self._lbl_linhas.setText(f"Linhas: {linhas:,}".replace(",", "."))

    def habilitar(self):
        # Só Analisar fica ativo ao abrir projeto; o resto espera o índice.
        self._btn_analisar.setEnabled(True)
        self._btn_cabecalhos.setEnabled(True)
        self._btn_cabecalhos.setToolTip(
            "Inclui # nome/caminho em .py, .txt e formatos compatíveis com #."
        )
        _tip = "Execute 'Analisar projeto' primeiro"
        for btn in (self._btn_formatar, self._btn_docstrings,
                    self._btn_documentar, self._btn_terminal,
                    self._btn_readme, self._btn_site,
                    self._btn_performance, self._btn_limpar_temp):
            btn.setEnabled(False)
            btn.setToolTip(_tip)

    def bloquear_botoes(self):
        self._btn_analisar.setEnabled(False)
        self._btn_cabecalhos.setEnabled(False)
        self._btn_formatar.setEnabled(False)
        self._btn_docstrings.setEnabled(False)
        self._btn_documentar.setEnabled(False)
        self._btn_readme.setEnabled(False)
        self._btn_site.setEnabled(False)
        self._btn_performance.setEnabled(False)
        self._btn_limpar_temp.setEnabled(False)

    def desbloquear_botoes(self):
        for btn in (self._btn_analisar, self._btn_cabecalhos,
                    self._btn_formatar,
                    self._btn_docstrings, self._btn_documentar,
                    self._btn_terminal):
            btn.setEnabled(True)
            btn.setToolTip("")
        self._btn_cabecalhos.setToolTip(
            "Inclui # nome/caminho em .py, .txt e formatos compatíveis com #."
        )
        # Ícones do topo: restaura tooltip descritivo (é o único label visível)
        self._btn_readme.setEnabled(True)
        self._btn_readme.setToolTip("Gerar README GitHub")
        self._btn_site.setEnabled(True)
        self._btn_site.setToolTip("Gerar Estrutura do Site")
        self._btn_performance.setEnabled(True)
        self._btn_performance.setToolTip("Atualizar Log de Performance")
        self._btn_limpar_temp.setEnabled(True)
        self._btn_limpar_temp.setToolTip("Limpar arquivos temporários")

    def iniciar_spinner(self, texto: str):
        self._spinner_texto = texto
        self._spinner_idx   = 0
        self._timer_spinner.start()

    def parar_spinner(self):
        self._timer_spinner.stop()

    def atualizar_texto_spinner(self, texto: str):
        self._spinner_texto = texto

    def _tick_spinner(self):
        frame = self._spinner_frames[self._spinner_idx % len(self._spinner_frames)]
        self.set_status(f"{frame} {self._spinner_texto}", "status_rodando")
        self._spinner_idx += 1

class _CantoWidget(QWidget):
    """Corner widget que também desenha a linha inferior da tab bar."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("_CantoWidget { background: transparent; }")

    def paintEvent(self, event):
        super().paintEvent(event)
        t = tema_global()
        cor = t.cor("interface.fundo_aba_ativa", BORDA_GERAL)
        painter = QPainter(self)
        pen = QPen(QColor(cor), 2)
        painter.setPen(pen)
        y = TerminalTabBar.H - 1
        painter.drawLine(0, y, self.width(), y)
        painter.end()

# ══════════════════════════════════════════════════════════════════════════════
# PainelProjeto (widget principal)
# ══════════════════════════════════════════════════════════════════════════════

class PainelProjeto(QWidget):
    """
    Painel da aba Projeto — status e ações do SAC.
    O grafo de dependências fica em .hen/sac/_dados_/arquitetura.md.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(_construir_css())  # lê do tema ativo, não constante fixa
        self._sac                = None
        self._host               = None
        self._thread_formata:    _FormataThread      | None = None
        self._thread_cabecalhos: _CabecalhosThread   | None = None
        self._thread_docstrings: _DocstringsThread   | None = None
        self._thread_documentar: DocumentarThread    | None = None
        self._thread_readme:     _ReadmeThread       | None = None  # IMP-E
        self._thread_site:       _SiteThread         | None = None  # IMP-F
        self._thread_performance: _PerformanceThread | None = None
        self._construir()
        log.ok(_ARQ, "__init__", "PainelProjeto pronto")

    def _construir(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Sem QTabWidget — apenas o painel de status direto
        self._aba_status = _AbaStatus()
        lay.addWidget(self._aba_status)

        self._aba_status._btn_analisar.clicked.connect(self._analisar)
        self._aba_status._btn_cabecalhos.clicked.connect(
            self._atualizar_cabecalhos
        )
        self._aba_status._btn_formatar.clicked.connect(self._formatar)
        self._aba_status._btn_docstrings.clicked.connect(self._gerar_docstrings)
        self._aba_status._btn_documentar.clicked.connect(self._documentar)
        self._aba_status._btn_readme.clicked.connect(self._gerar_readme)         # IMP-E
        self._aba_status._btn_site.clicked.connect(self._gerar_site)           # IMP-F
        self._aba_status._btn_performance.clicked.connect(self._gerar_performance)
        self._aba_status._btn_terminal.clicked.connect(
            self._abrir_painel_terminal
        )
        self._aba_status._btn_diario.clicked.connect(self._abrir_diario)
        self._aba_status._btn_limpar_temp.clicked.connect(self._limpar_temp)

    def _abrir_diario(self):
        if not self._sac:
            log.aviso(_ARQ, "_abrir_diario", "SAC não definido")

            return

        conhecimento = self._sac._conhecimento
        conhecimento._migrar_dados_legados()
        pasta_sac = conhecimento.pasta_sac
        if not pasta_sac:
            log.aviso(_ARQ, "_abrir_diario", "pasta do SAC não definida")

            return

        caminho = pasta_sac / "NOTAS.hen"
        caminho_legado = pasta_sac / "NOTAS.hen"
        if not caminho.exists() and caminho_legado.exists():
            caminho = caminho_legado

        if not caminho.exists():
            template = (
                "# NOTAS.hen\n"
                "# Notas do projeto — o SAC nunca sobrescreve este arquivo.\n"
                "# Use para registrar o que está acontecendo, decisões e problemas.\n\n"
                "─────────────────────────────────────────────────────\n"
                "  HOJE\n"
                "─────────────────────────────────────────────────────\n\n"
                "• \n\n"
                "─────────────────────────────────────────────────────\n"
                "  PROBLEMAS / DECISÕES\n"
                "─────────────────────────────────────────────────────\n\n"
                "• \n\n"
                "─────────────────────────────────────────────────────\n"
                "  PRÓXIMOS PASSOS\n"
                "─────────────────────────────────────────────────────\n\n"
                "[ ] \n"
            )
            try:
                caminho.parent.mkdir(parents=True, exist_ok=True)
                caminho.write_text(template, encoding="utf-8")
                log.ok(_ARQ, "_abrir_diario", "NOTAS.hen criado")
            except Exception as e:
                log.erro(_ARQ, "_abrir_diario", f"erro ao criar NOTAS.hen: {e}")

                return

        try:
            if self._host is None:
                log.aviso(_ARQ, "_abrir_diario", "host do núcleo indisponível")
                return
            resultado = self._host.open_file(str(caminho))
            from _NUCLEO_.contratos import CapabilityUnavailable
            if isinstance(resultado, CapabilityUnavailable):
                self._host.show_status(resultado.message, 7000, error=True)
                return
            log.ok(_ARQ, "_abrir_diario", f"NOTAS aberto: {caminho}")
        except Exception as e:
            log.erro(_ARQ, "_abrir_diario", f"erro ao abrir NOTAS: {e}")

    def _abrir_painel_terminal(self):
        if self._host is None or self._sac is None:
            return
        resultado = self._host.abrir_sac_terminal(self._sac)
        from _NUCLEO_.contratos import CapabilityUnavailable
        if isinstance(resultado, CapabilityUnavailable):
            self._host.show_status(resultado.message, 7000, error=True)

    def set_sac(self, sac):
        self._sac = sac
        sac.alerta_usuario.connect(self._ao_alerta)
        sac._indice.indice_atualizado.connect(self._ao_indexado)
        self._aba_status.habilitar()
        log.ok(_ARQ, "set_sac", "SAC conectado")

    def set_host(self, host) -> None:
        self._host = host

    def set_projeto(self, caminho: str):
        if caminho:
            log.info(_ARQ, "set_projeto", caminho)
            self._aba_status.set_status(
                "Projeto aberto — clique em Analisar para indexar.", "status"
            )
        else:
            self._aba_status.set_status("Aguardando projeto...", "status")

    def _ao_indexado(self, indice, grafo, modulos):
        total_arqs    = len(indice)
        total_fns     = sum(len(v.get("funcoes", [])) for v in indice.values())
        total_classes = sum(len(v.get("classes", [])) for v in indice.values())
        total_imports = sum(len(v.get("imports", v.get("importacoes", []))) for v in indice.values())
        # total_linhas_py: só arquivos Python (indexados)
        # total_linhas: TODOS os arquivos de texto do projeto (HTML, CSS, JS…)
        # calculado em _contar_linhas_projeto() dentro do worker e passado via modulos
        total_linhas  = modulos.get("__total_linhas__") \
                        or sum(v.get("linhas", 0) for v in indice.values())

        log.ok(_ARQ, "_ao_indexado", f"{total_arqs} arquivos · {total_fns} funções · {total_linhas} linhas")
        log_print.ok(f"✓ {total_arqs} arq · {total_fns} funções · {total_classes} classes · {total_linhas} linhas")
        self._aba_status.parar_spinner()
        self._aba_status.desbloquear_botoes()
        self._aba_status.set_status(f"✓ {total_arqs} arquivos indexados", "status_ok")
        self._aba_status.set_info(total_fns, total_classes, total_imports, 0, total_linhas)

    def _ao_alerta(self, mensagem: str, total: int):
        log.aviso(_ARQ, "_ao_alerta", mensagem)
        if total > 0:
            log_print.aviso(f"⚠ {total} alerta(s) detectado(s) no projeto")
            self._aba_status.set_status(f"⚠ {total} alerta(s)", "status_alerta")
            self._aba_status._lbl_alertas.setText(f"Alertas: {total}")

    def _limpar_temp(self):
        """Apaga arquivos temporários/lixo do projeto que poluem a árvore:
        *.bak, *.beck, *_patch.py, *_patch_*.py, *.orig, *.tmp — exceto
        pastas de ambiente (.venv, .git, __pycache__, .hen)."""
        import pathlib
        if not self._sac or not self._sac._projeto_path:
            log.aviso(_ARQ, "_limpar_temp", "projeto não definido")
            return

        raiz    = pathlib.Path(self._sac._projeto_path)
        IGNORAR = {".venv", ".git", "__pycache__", ".hen", ".hen", "node_modules"}

        # padrões de extensão e padrões de nome a varrer
        SUFIXOS  = {".bak", ".beck", ".orig", ".tmp"}
        # para _patch: qualquer arquivo cujo stem termina em _patch ou _patch_<algo>
        def _e_temp(p: pathlib.Path) -> bool:
            if p.suffix.lower() in SUFIXOS:
                return True
            stem = p.stem.lower()
            return stem.endswith("_patch") or "_patch_" in stem

        removidos     = 0
        tamanho_bytes = 0

        for arq in raiz.rglob("*"):
            # pula se alguma parte do caminho é pasta ignorada
            if any(parte in IGNORAR for parte in arq.parts):
                continue
            if not arq.is_file():
                continue
            if not _e_temp(arq):
                continue
            try:
                tamanho_bytes += arq.stat().st_size
                arq.unlink()
                removidos += 1
            except Exception as e:
                log.aviso(_ARQ, "_limpar_temp", f"não removeu {arq.name}: {e}")

        if removidos == 0:
            msg = "Nenhum arquivo temporário encontrado"
            log.info(_ARQ, "_limpar_temp", msg)
            log_print.info(f"ℹ {msg}")
            self._aba_status.set_status(msg, "status")
        else:
            mb = tamanho_bytes / (1024 * 1024)
            unidade = f"{mb:.1f} MB" if mb >= 1 else f"{tamanho_bytes / 1024:.0f} KB"
            msg = f"✓ {removidos} arquivo(s) temporário(s) removido(s) · {unidade} liberado(s)"
            log.ok(_ARQ, "_limpar_temp", msg)
            log_print.ok(msg)
            self._aba_status.set_status(f"✓ {removidos} temp(s) removido(s)", "status_ok")

    def _analisar(self):
        if not self._sac:
            log.aviso(_ARQ, "_analisar", "SAC não definido")

            return

        log.info(_ARQ, "_analisar", "reindexação manual solicitada")
        log_print.info("Analisando projeto...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Analisando projeto...")
        self._sac._indice._indexar_projeto_completo()

    def _atualizar_cabecalhos(self):
        if self._thread_cabecalhos and self._thread_cabecalhos.isRunning():

            return

        if not self._sac or not self._sac._projeto_path:
            log.aviso(_ARQ, "_atualizar_cabecalhos", "projeto não definido")
            self._aba_status.set_status("Projeto não definido.", "status_alerta")

            return

        log.info(
            _ARQ, "_atualizar_cabecalhos",
            "atualização dos cabeçalhos solicitada",
        )
        log_print.info("Atualizando cabeçalhos dos arquivos com comentário #...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Atualizando cabeçalhos...")
        self._thread_cabecalhos = _CabecalhosThread(
            Path(self._sac._projeto_path), self
        )
        self._thread_cabecalhos.concluido.connect(
            self._ao_cabecalhos_concluido
        )
        self._thread_cabecalhos.erro.connect(self._ao_cabecalhos_erro)
        self._thread_cabecalhos.start()

    def _ao_cabecalhos_concluido(
        self, total: int, atualizados: int, falhas: int
    ):
        self._aba_status.parar_spinner()
        if falhas:
            mensagem = (
                f"⚠ {atualizados}/{total} cabeçalho(s) atualizado(s) · "
                f"{falhas} falha(s); consulte o log."
            )
            self._aba_status.set_status(mensagem, "status_alerta")
            log_print.aviso(mensagem)
        else:
            mensagem = (
                f"✓ {atualizados}/{total} cabeçalho(s) atualizado(s)"
            )
            self._aba_status.set_status(mensagem, "status_ok")
            log_print.ok(mensagem)
        self._aba_status.desbloquear_botoes()

    def _ao_cabecalhos_erro(self, erro: str):
        log.erro(_ARQ, "_ao_cabecalhos_erro", erro)
        log_print.erro(f"✗ Erro ao atualizar cabeçalhos: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(
            f"✗ {erro[:60]}", "status_alerta"
        )
        self._aba_status.desbloquear_botoes()

# VIRA:
    def _formatar(self):
        if self._thread_formata and self._thread_formata.isRunning():

            return

        if not self._sac or not self._sac._projeto_path:
            log.aviso(_ARQ, "_formatar", "projeto não definido")

            return

        log.info(_ARQ, "_formatar", "iniciando formatação do código")
        log_print.info("Formatando código do projeto...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Formatando código...")
        self._thread_formata = _FormataThread(self._sac._projeto_path, self)
        self._thread_formata.concluido.connect(self._ao_formatar_concluido)
        self._thread_formata.erro.connect(self._ao_formatar_erro)
        self._thread_formata.start()

    def _ao_formatar_concluido(self, saida: str):
        log.ok(_ARQ, "_ao_formatar_concluido", "formatação concluída")
        log_print.ok("✓ Formatação concluída")
        self._aba_status.parar_spinner()
        self._aba_status.set_status("✓ Formatação concluída", "status_ok")
        self._aba_status.desbloquear_botoes()

    def _ao_formatar_erro(self, erro: str):
        log.erro(_ARQ, "_ao_formatar_erro", erro)
        log_print.erro(f"✗ Erro na formatação: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(f"✗ {erro[:60]}", "status_alerta")
        self._aba_status.desbloquear_botoes()

    # ── Docstrings ────────────────────────────────────────────────────────────

    def _gerar_docstrings(self):
        if self._thread_docstrings and self._thread_docstrings.isRunning():

            return

        if not self._sac:

            return

        log.info(_ARQ, "_gerar_docstrings", "iniciando geração de docstrings")
        log_print.info("Gerando docstrings com IA...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Gerando docstrings com IA...")
        self._thread_docstrings = _DocstringsThread(self._sac, self)
        self._thread_docstrings.progresso.connect(
            lambda msg: self._aba_status.atualizar_texto_spinner(msg[:60])
        )
        self._thread_docstrings.progresso.connect(log_print.info)
        self._thread_docstrings.concluido.connect(self._ao_docstrings_concluido)
        self._thread_docstrings.erro.connect(self._ao_docstrings_erro)
        self._thread_docstrings.start()

    def _ao_docstrings_concluido(self, saida: str):
        inseridas = saida.count("✅ Docstring inserida")
        log.ok(_ARQ, "_ao_docstrings_concluido", f"{inseridas} docstring(s)")
        log_print.ok(f"✓ {inseridas} docstring(s) inserida(s)")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(
            f"✓ {inseridas} docstring(s) inserida(s)", "status_ok"
        )
        self._aba_status.desbloquear_botoes()

    def _ao_docstrings_erro(self, erro: str):
        log.erro(_ARQ, "_ao_docstrings_erro", erro)
        log_print.erro(f"✗ Erro nas docstrings: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(f"✗ {erro[:60]}", "status_alerta")
        self._aba_status.desbloquear_botoes()

    # ── Documentar Projeto ────────────────────────────────────────────────────

    def _documentar(self):
        if not self._sac:
            log.aviso(_ARQ, "_documentar", "SAC não definido")

            return

        if self._thread_documentar and self._thread_documentar.isRunning():

            return

        log.info(_ARQ, "_documentar", "iniciando documentação do projeto")
        log_print.info("Documentando o projeto com IA...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Documentando pastas...")
        self._thread_documentar = DocumentarThread(self._sac, self)
        self._thread_documentar.progresso.connect(self._ao_documentar_progresso)
        self._thread_documentar.progresso.connect(log_print.info)
        self._thread_documentar.concluido.connect(self._ao_documentar_concluido)
        self._thread_documentar.erro.connect(self._ao_documentar_erro)
        self._thread_documentar.start()

    def _ao_documentar_progresso(self, mensagem: str):
        txt = mensagem.strip()
        if txt:
            self._aba_status.set_status(txt[:60], "status_rodando")

    def _ao_documentar_concluido(self, caminho: str):
        log.ok(_ARQ, "_ao_documentar_concluido", caminho)
        log_print.ok(f"✓ Documentação gerada → {caminho}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status("✓ Documentação gerada", "status_ok")
        self._aba_status.desbloquear_botoes()

    def _ao_documentar_erro(self, erro: str):
        log.erro(_ARQ, "_ao_documentar_erro", erro)
        log_print.erro(f"✗ Erro na documentação: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(f"✗ {erro[:60]}", "status_alerta")
        self._aba_status.desbloquear_botoes()

    # ── Gerar README GitHub (IMP-E) ───────────────────────────────────────

    def _gerar_readme(self):
        if self._thread_readme and self._thread_readme.isRunning():
            return
        if not self._sac:
            return
        log.info(_ARQ, "_gerar_readme", "iniciando geração do README GitHub")
        log_print.info("Gerando README GitHub com IA...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Gerando README GitHub...")
        self._thread_readme = _ReadmeThread(self._sac, self)
        self._thread_readme.concluido.connect(self._ao_readme_concluido)
        self._thread_readme.erro.connect(self._ao_readme_erro)
        self._thread_readme.start()

    def _ao_readme_concluido(self, caminho: str):
        log.ok(_ARQ, "_ao_readme_concluido", caminho)
        log_print.ok(f"✓ README.md gerado na raiz do projeto → {caminho}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status("✓ README.md gerado na raiz", "status_ok")
        self._aba_status.desbloquear_botoes()

    def _ao_readme_erro(self, erro: str):
        log.erro(_ARQ, "_ao_readme_erro", erro)
        log_print.erro(f"✗ Erro no README: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(f"✗ {erro[:60]}", "status_alerta")
        self._aba_status.desbloquear_botoes()

    # ── Atualizar Log de Performance ──────────────────────────────────────

    def _gerar_performance(self):
        if self._thread_performance and self._thread_performance.isRunning():
            return
        if not self._sac:
            return
        log.info(_ARQ, "_gerar_performance", "iniciando atualização do log de performance")
        log_print.info("Atualizando _DOC_PERFORMANCE.txt com base nas notas...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Atualizando Log de Performance...")
        self._thread_performance = _PerformanceThread(self._sac, self)
        self._thread_performance.concluido.connect(self._ao_performance_concluido)
        self._thread_performance.erro.connect(self._ao_performance_erro)
        self._thread_performance.start()

    def _ao_performance_concluido(self, caminho: str):
        log.ok(_ARQ, "_ao_performance_concluido", caminho)
        log_print.ok(f"✓ _DOC_PERFORMANCE.txt atualizado → {caminho}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status("✓ Log de Performance atualizado", "status_ok")
        self._aba_status.desbloquear_botoes()

    def _ao_performance_erro(self, erro: str):
        log.aviso(_ARQ, "_ao_performance_erro", erro)
        log_print.aviso(f"⚠ Performance: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(f"⚠ {erro[:60]}", "status_alerta")
        self._aba_status.desbloquear_botoes()

    # ── Gerar Estrutura do Site (IMP-F) ───────────────────────────────────

    def _gerar_site(self):
        if self._thread_site and self._thread_site.isRunning():
            return
        if not self._sac:
            return
        log.info(_ARQ, "_gerar_site", "iniciando geração da estrutura do site")
        log_print.info("Gerando Estrutura do Site com IA...")
        self._aba_status.bloquear_botoes()
        self._aba_status.iniciar_spinner("Gerando Estrutura do Site...")
        self._thread_site = _SiteThread(self._sac, self)
        self._thread_site.concluido.connect(self._ao_site_concluido)
        self._thread_site.erro.connect(self._ao_site_erro)
        self._thread_site.start()

    def _ao_site_concluido(self, caminho: str):
        log.ok(_ARQ, "_ao_site_concluido", caminho)
        log_print.ok(f"✓ ESTRUTURA_SITE.txt gerado → {caminho}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status("✓ ESTRUTURA_SITE.txt gerado", "status_ok")
        self._aba_status.desbloquear_botoes()

    def _ao_site_erro(self, erro: str):
        log.erro(_ARQ, "_ao_site_erro", erro)
        log_print.erro(f"✗ Erro na estrutura: {erro[:80]}")
        self._aba_status.parar_spinner()
        self._aba_status.set_status(f"✗ {erro[:60]}", "status_alerta")
        self._aba_status.desbloquear_botoes()

    def atualizar_tema(self, tema: dict = None): # recria CSS com cores novas do tema
        self.setStyleSheet(_construir_css())
        # recria ícones dos botões com cor nova
        self._aba_status._btn_analisar.setIcon(icone_tema("mdi.refresh"))
        self._aba_status._btn_formatar.setIcon(icone_tema("mdi.code-braces"))
        self._aba_status._btn_docstrings.setIcon(icone_tema("mdi.text-box-plus-outline"))
        self._aba_status._btn_documentar.setIcon(icone_tema("mdi.book-open-variant"))
        self._aba_status._btn_terminal.setIcon(icone_tema("mdi.console"))
        self._aba_status._btn_readme.setIcon(icone_tema("mdi.file-document-outline"))
        self._aba_status._btn_site.setIcon(icone_tema("mdi.web"))
        self._aba_status._btn_performance.setIcon(icone_tema("mdi.speedometer"))
        log.ok(_ARQ, "atualizar_tema", "tema reaplicado")
