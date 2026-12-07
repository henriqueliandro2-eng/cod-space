# 📁 _EDITOR_/Editor_Hen/__init__.py
"""
Editor completo — versão final Hen.
Pacote Editor_Hen/ — CodeEditor e helpers extraídos em sub-arquivos.

A estrutura interna do editor fica separada por responsabilidade:
Core, Funcionalidades, Indexador, Ui e autocomplete.
"""
import os
import re as _re
import threading
import time
import hashlib
import json
from PySide6.QtWidgets import (
    QPlainTextEdit, QFileDialog, QMessageBox, QTextEdit,
    QWidget, QHBoxLayout, QPushButton, QToolButton, QLabel,
    QListWidget, QListWidgetItem, QAbstractItemView,
)
from PySide6.QtGui     import QFont, QColor, QTextCursor, QPainter, QSyntaxHighlighter
from PySide6.QtCore    import Signal, Slot, QRect, QTimer, QObject, QEvent, Qt, QThread
from _NUCLEO_.contratos import CapabilityUnavailable, EditorHost
from _MOTORES_.TRADUTOR import traduzir
from CONFIGURA_ import ( FONTE_EDITOR, FONTE_EDITOR_PADRAO, FONTE_EDITOR_MIN, FONTE_EDITOR_MAX, FONTE_UI,
FUNDO_PAPEL, COR_TEXTO_PAPEL, COR_PALTA_PAPEL, COR_GUTER_CURSOR, PASTA_APPDATA,
)
from CONFIGURA_.gerenciador_tema import tema_global
from LOG_.log import log
_RE_DEF_CLASS_LENS = _re.compile(r"^\s*(def |async def |class )")
_HANDLE_OUTLINE_LARGURA = 4   # largura da alça de redimensionamento (px)

def _modo_wrap(nome: str):
    """Obtém um modo de quebra compatível com as variações do PySide6."""
    enum = getattr(QPlainTextEdit, "LineWrapMode", None)
    if enum is not None:
        valor = getattr(enum, nome, None)
        if valor is not None:
            return valor
    return getattr(QPlainTextEdit, nome, None)


class _EditorAcoesMixin:
    """Ações opcionais removidas; o editor nativo continua disponível."""


class _EditorDobramentoMixin:
    """Dobramento avançado opcional; mantém a API usada pelo editor."""

    def _es_dobravel(self, texto: str, extensao: str, proximo_txt: str = "") -> bool:
        return False


class FoldRegion:
    """Região dobrável de um documento .hen.

    O cabeçalho fica visível e os blocos filhos são ocultados com
    ``QTextBlock.setVisible``. Usar blocos, em vez de números fixos, faz a
    região acompanhar inserções e remoções de linhas.
    """

    def __init__(self, start_block, end_block):
        self.start_block = start_block
        self.end_block = end_block
        self.collapsed = False


def _fonte_padrao() -> int:
    return FONTE_EDITOR_PADRAO


class EstadoEditor:
    def __init__(self):
        self._posicao = (1, 0, 0)
        self._breakpoints = set()
        self._bookmarks = set()
        self._folds = set()
        self._caminho_arquivo = None
        self._texto_original = ""

    def definir_caminho(self, caminho):
        self._caminho_arquivo = os.path.abspath(caminho) if caminho else None

    def definir_texto_original(self, texto):
        self._texto_original = texto or ""
    def definir_posicao(self, linha, coluna, scroll): self._posicao = (linha, coluna, scroll)
    def definir_breakpoints(self, valores): self._breakpoints = set(valores or [])
    def definir_bookmarks(self, valores): self._bookmarks = set(valores or [])
    def definir_folds(self, valores): self._folds = set(valores or [])
    def _arquivo_estado(self):
        if not self._caminho_arquivo:
            return None
        try:
            from _APPDATA_ import appdata
            pasta = appdata.estado_editor_hen
        except Exception:
            pasta = os.path.join(PASTA_APPDATA, "estado_editor", "estado_editor_hen")
        os.makedirs(pasta, exist_ok=True)
        chave = hashlib.sha256(self._caminho_arquivo.encode("utf-8")).hexdigest()
        return os.path.join(pasta, f"{chave}.json")

    def salvar(self):
        caminho = self._arquivo_estado()
        if not caminho:
            return False
        dados = {
            "posicao": list(self._posicao),
            "breakpoints": sorted(self._breakpoints),
            "bookmarks": sorted(self._bookmarks),
            "folds": sorted(self._folds),
        }
        temporario = caminho + ".tmp"
        try:
            with open(temporario, "w", encoding="utf-8") as arquivo:
                json.dump(dados, arquivo, ensure_ascii=False, indent=2)
            os.replace(temporario, caminho)
            return True
        except (OSError, TypeError, ValueError):
            try:
                if os.path.exists(temporario):
                    os.remove(temporario)
            except OSError:
                pass
            return False

    def carregar(self):
        caminho = self._arquivo_estado()
        if not caminho or not os.path.isfile(caminho):
            return False
        try:
            with open(caminho, encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            posicao = dados.get("posicao", self._posicao)
            if isinstance(posicao, (list, tuple)) and len(posicao) == 3:
                self._posicao = tuple(int(valor) for valor in posicao)
            self._breakpoints = set(int(valor) for valor in dados.get("breakpoints", []))
            self._bookmarks = set(int(valor) for valor in dados.get("bookmarks", []))
            self._folds = set(int(valor) for valor in dados.get("folds", []))
            return True
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return False
    def obter_breakpoints(self): return self._breakpoints
    def obter_bookmarks(self): return self._bookmarks
    def obter_folds(self): return self._folds
    def obter_posicao(self): return self._posicao


class ReguaErros(QWidget):
    LARGURA = 20

    def set_erros(self, erros): self._erros = erros or {}
    def set_breakpoints(self, valores): self._breakpoints = set(valores or [])


class MetricasEditor:
    def __init__(self, editor): self.editor = editor

    def largura_area_numeros(self):
        """Calcula a largura real necessária para todos os itens do gutter."""
        area = self.editor.area_numeros
        largura_digito = self.editor.fontMetrics().horizontalAdvance("0")
        digitos = max(2, len(str(self.editor.document().blockCount())))

        return (
            area.larg_git
            + area.pad
            + area.larg_guiter
            + area.pad
            + largura_digito * digitos
            + area.pad
            + area.larg_seta
            + area.pad
            + area.pad
        )

    def atualizar_margem(self, *_):
        """Atualiza a geometria do gutter e as margens do editor."""
        largura = self.largura_area_numeros()
        self.editor.area_numeros.setGeometry(
            0, 0, largura, self.editor.height()
        )

        atualizar_geometria = getattr(
            self.editor, "_atualizar_geometria_outline", None
        )
        if callable(atualizar_geometria):
            atualizar_geometria()

        self.editor.area_numeros.update()


class AutoIndentacao:
    def __init__(self, editor): self.editor = editor


class RealceSintaxePython(QSyntaxHighlighter):
    def __init__(self, document, *_):
        super().__init__(document)

    def highlightBlock(self, text: str):
        """Implementação neutra para o realçador Python simplificado."""
        return None

    def definir_linha_cursor_tag(self, *_): return None
    def definir_selecao_tag(self, *_): return None


class IrParaDefinicao:
    def __init__(self, editor): self.editor = editor
    def ao_click_mouse(self, *_): return False
    def ao_mover_mouse(self, *_): return None
    def _limpar_destaque_hover(self): return None
    def ir_para_definicao(self): return None
    def voltar(self): return None


class GerenciadorMultiplosCursores:
    def __init__(self, editor): self.editor = editor
    def ao_click(self, *_): return False
    def ao_mover_coluna(self, *_): return False
    def finalizar_arrasto_coluna(self): return False
    def cancelar(self): return None


class FindReferences:
    def __init__(self, editor): self.editor = editor
    def buscar_com_arquivo(self, *_): return None


class BarraStatus(QWidget):
    ALTURA = 20

    def atualizar_arquivo(self, *_): return None
    def posicionar(self): return None


class PainelBuscaSubstituicao(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        from PySide6.QtWidgets import QLineEdit
        self._campo_busca = QLineEdit(self)
        # Este painel é mantido apenas por compatibilidade com os atalhos
        # antigos. A busca inline ainda não está implementada neste editor,
        # portanto o QLineEdit não pode ficar visível sobre a folha.
        self._campo_busca.hide()
        self.hide()

    def abrir_busca(self): self.hide()
    def abrir_substituicao(self): self.hide()
    def _buscar(self): return None
    def _buscar_anterior(self): return None
    def _reposicionar(self): return None


class ValidadorImports(QObject):
    erros_detectados = Signal(dict)

    def __init__(self, editor): super().__init__(editor)
    def verificar_agora(self): self.erros_detectados.emit({})


class StickyScroll(QWidget):
    def __init__(self, editor): super().__init__(editor)
    def _atualizar(self): return None


class PopupQuickFix(QWidget):
    def __init__(self, editor): super().__init__(editor); self._linha = -1
    def mostrar(self, *_args, **_kwargs): self.show()
    def fechar(self): self.hide()
    def linha_atual(self): return self._linha

def _ler_arquivo(caminho: str) -> tuple[str, str]:
    for enc in ('utf-8', 'utf-8-sig', 'cp1252', 'latin-1'):
        try:
            with open(caminho, 'r', encoding=enc) as f:

                return f.read(), enc

        except (UnicodeDecodeError, LookupError):
            continue
    with open(caminho, 'rb') as f:

        return f.read().decode('latin-1', errors='replace'), 'latin-1'

# ── Sub-arquivos deste pacote ──────────────────────────────────────────────────
from .Funcionalidades._code_lens import (  # noqa: F401
    _CodeLensOverlay,
    _extrair_nome_lens,
    _PautaGutterOverlay,
)
from .Funcionalidades._barra_salto import _BarraSalto  # noqa: F401
from .Funcionalidades._cursor_personalizado import (  # noqa: F401
    _GerenciadorCursorPersonalizado,
)
from .Funcionalidades._float_menu_hen import _FloatHenMenu  # noqa: F401
from .Funcionalidades._numeros_linha_hen import AreaNumerosLinhaHen  # noqa: F401
from .Core._blocos_arquivo_hen import (
    extrair_blocos,
    nome_do_cabecalho,
    resolver_caminho_arquivo,
)


class _AutocompleteIndexWorker(QThread):
    """Lê o projeto fora da thread da interface e produz termos de autocomplete."""

    indexado = Signal(list, int)

    _IGNORAR = {
        ".git", ".hen", ".venv", "venv", "__pycache__",
        "node_modules", "dist", "build", ".mypy_cache", ".tox",
    }
    _TAMANHO_MAXIMO_TEXTO = 2 * 1024 * 1024
    _LIMITE_TERMOS = 60000
    _RE_TERMO = _re.compile(r"[\wÀ-ÿ][\wÀ-ÿ._-]*", _re.UNICODE)

    def __init__(self, raiz: str, geracao: int, parent=None):
        super().__init__(parent)
        self.setObjectName("AutocompleteIndex")
        self._raiz = raiz
        self._geracao = geracao

    @classmethod
    def _adicionar_nome(cls, termos: set[str], nome: str):
        if nome:
            termos.add(nome)
            stem, _ = os.path.splitext(nome)
            if stem:
                termos.add(stem)

    @classmethod
    def _arquivo_texto(cls, caminho: str) -> str:
        try:
            if os.path.getsize(caminho) > cls._TAMANHO_MAXIMO_TEXTO:
                return ""
            with open(caminho, "rb") as arquivo:
                bruto = arquivo.read(cls._TAMANHO_MAXIMO_TEXTO + 1)
            if b"\x00" in bruto:
                return ""
            return bruto.decode("utf-8-sig", errors="ignore")
        except (OSError, UnicodeError):
            return ""

    def run(self):
        termos: set[str] = set()
        try:
            for pasta, pastas, arquivos in os.walk(self._raiz):
                if self.isInterruptionRequested():
                    return

                pastas[:] = [
                    nome for nome in pastas
                    if nome not in self._IGNORAR
                    and not nome.startswith(".")
                ]

                for nome_pasta in pastas:
                    self._adicionar_nome(termos, nome_pasta)

                for nome_arquivo in arquivos:
                    if self.isInterruptionRequested():
                        return

                    self._adicionar_nome(termos, nome_arquivo)
                    caminho = os.path.join(pasta, nome_arquivo)
                    texto = self._arquivo_texto(caminho)
                    if texto:
                        termos.update(self._RE_TERMO.findall(texto))

                    if len(termos) >= self._LIMITE_TERMOS:
                        break

                if len(termos) >= self._LIMITE_TERMOS:
                    break

            resultado = sorted(
                termos,
                key=lambda valor: (valor.casefold(), len(valor), valor),
            )[:self._LIMITE_TERMOS]
            self.indexado.emit(resultado, self._geracao)
        except Exception:
            # O autocomplete nunca pode derrubar o editor por causa de um
            # arquivo ilegível, removido durante a varredura ou sem permissão.
            self.indexado.emit([], self._geracao)


class GerenciadorAutocompleteHen(QObject):
    """Autocomplete do projeto inteiro para o Editor Caderno."""

    _RE_PREFIXO = _re.compile(r"[\wÀ-ÿ][\wÀ-ÿ._/\\-]*$", _re.UNICODE)

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self._project_path: str | None = None
        self._termos: list[str] = []
        self._geracao = 0
        self._worker: _AutocompleteIndexWorker | None = None
        self._inserindo = False

        self._lista = QListWidget(editor.viewport())
        self._lista.setWindowFlags(Qt.Widget)
        self._lista.setFocusPolicy(Qt.NoFocus)
        self._lista.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._lista.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._lista.setStyleSheet("""
            QListWidget {
                background: #111111;
                color: #e6d7b0;
                border: 1px solid #4ec994;
                padding: 2px;
                font-size: 11px;
            }
            QListWidget::item {
                padding: 3px 8px;
            }
            QListWidget::item:selected {
                background: #174a3a;
                color: #ffffff;
            }
        """)
        self._lista.itemClicked.connect(self._ao_item_clicado)
        self._lista.hide()

    def set_project_path(self, caminho):
        self._project_path = (
            os.path.abspath(caminho)
            if caminho and os.path.isdir(caminho)
            else None
        )
        self._termos = []
        self._geracao += 1
        self.fechar()

        if not self._project_path:
            return

        anterior = self._worker
        if anterior is not None and anterior.isRunning():
            anterior.requestInterruption()
            anterior.wait(150)

        self._worker = _AutocompleteIndexWorker(
            self._project_path,
            self._geracao,
            self,
        )
        self._worker.indexado.connect(self._ao_indice_pronto)
        self._worker.finished.connect(self._ao_indexador_finalizado)
        self._worker.start()

    def _ao_indexador_finalizado(self):
        worker = self.sender()
        if worker is self._worker and not worker.isRunning():
            self._worker = None

    def _ao_indice_pronto(self, termos: list[str], geracao: int):
        if geracao != self._geracao:
            return
        self._termos = termos

    def _termos_do_documento_atual(self) -> set[str]:
        texto = self.editor.toPlainText()
        termos = set(_AutocompleteIndexWorker._RE_TERMO.findall(texto))
        caminho = getattr(self.editor, "file_path", None)
        if caminho:
            termos.add(os.path.basename(caminho))
            stem, _ = os.path.splitext(os.path.basename(caminho))
            if stem:
                termos.add(stem)
        return termos

    def _prefixo_atual(self) -> str:
        cursor = self.editor.textCursor()
        linha = cursor.block().text()
        coluna = cursor.positionInBlock()
        trecho = linha[:coluna]
        encontrado = self._RE_PREFIXO.search(trecho)
        return encontrado.group(0) if encontrado else ""

    def _filtrar(self, prefixo: str) -> list[str]:
        termos = set(self._termos)
        termos.update(self._termos_do_documento_atual())
        procurado = prefixo.casefold()

        return sorted(
            (
                termo for termo in termos
                if termo.casefold().startswith(procurado)
                and termo.casefold() != procurado
            ),
            key=lambda valor: (valor.casefold(), len(valor), valor),
        )[:40]

    def atualizar(self, mostrar_todos: bool = False):
        if self._inserindo:
            return

        prefixo = self._prefixo_atual()
        if not mostrar_todos and not prefixo:
            self.fechar()
            return

        sugestoes = self._filtrar("" if mostrar_todos and not prefixo else prefixo)
        if not sugestoes:
            self.fechar()
            return

        self._lista.clear()
        for termo in sugestoes:
            item = QListWidgetItem(termo)
            item.setData(Qt.UserRole, termo)
            self._lista.addItem(item)

        self._lista.setCurrentRow(0)
        altura = min(
            240,
            max(28, self._lista.sizeHintForRow(0) * min(len(sugestoes), 10) + 6),
        )
        self._lista.setFixedSize(320, altura)

        rect = self.editor.cursorRect()
        x = max(0, rect.left())
        y = rect.bottom() + 3
        if y + altura > self.editor.viewport().height():
            y = max(0, rect.top() - altura - 3)
        if x + self._lista.width() > self.editor.viewport().width():
            x = max(0, self.editor.viewport().width() - self._lista.width())
        self._lista.move(x, y)
        self._lista.show()
        self._lista.raise_()

    def _inserir(self, valor: str):
        prefixo = self._prefixo_atual()
        cursor = self.editor.textCursor()
        if prefixo:
            cursor.setPosition(
                cursor.position() - len(prefixo),
                QTextCursor.MoveAnchor,
            )
            cursor.setPosition(
                cursor.position() + len(prefixo),
                QTextCursor.KeepAnchor,
            )

        self._inserindo = True
        try:
            cursor.insertText(valor)
            self.editor.setTextCursor(cursor)
        finally:
            self._inserindo = False
        self.fechar()

    def _ao_item_clicado(self, item: QListWidgetItem):
        self._inserir(str(item.data(Qt.UserRole) or item.text()))

    def ao_teclar(self, event) -> bool:
        """Processa somente teclas do popup; o restante segue para o editor."""
        if event.key() == Qt.Key_Space and event.modifiers() & Qt.ControlModifier:
            self.atualizar(mostrar_todos=True)
            return True

        if not self._lista.isVisible():
            return False

        if event.key() == Qt.Key_Escape:
            self.fechar()
            return True
        if event.key() in (Qt.Key_Up, Qt.Key_Down):
            delta = -1 if event.key() == Qt.Key_Up else 1
            linha = self._lista.currentRow() + delta
            self._lista.setCurrentRow(
                max(0, min(self._lista.count() - 1, linha)),
            )
            return True
        # Enter nunca confirma uma sugestão: no .hen ele sempre cria uma
        # nova linha. Tab é a única tecla de confirmação do autocomplete.
        if event.key() == Qt.Key_Tab and not event.modifiers():
            if self.editor.textCursor().hasSelection():
                # A seleção tem prioridade: o editor principal deve indentar
                # as linhas, nunca substituir tudo pela sugestão do popup.
                return False
            item = self._lista.currentItem()
            if item:
                self._inserir(str(item.data(Qt.UserRole) or item.text()))
            return True

        return False

    def fechar(self):
        self._lista.hide()

    def encerrar_threads(self):
        self.fechar()
        if self._worker is not None and self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.wait(500)

# ══════════════════════════════════════════════════════════════════════
# CodeEditor
# ══════════════════════════════════════════════════════════════════════

class CodeEditor(_EditorAcoesMixin, _EditorDobramentoMixin, QPlainTextEdit):
    """Editor de código principal da IDE hen."""

    arquivo_salvo      = Signal(str)
    navegar_arquivo    = Signal(str, int)  # (caminho_abs, linha) — vindo do outline busca global
    erros_atualizados  = Signal(int)       # emitido após lint: total de erros+avisos
    arquivo_exportado  = Signal(str)       # stub — Editor Caderno não exporta; mixin conecta mas nunca dispara

    def __init__(
        self,
        parent=None,
        tema: dict = None,
        editor_host: EditorHost | None = None,
    ):
        super().__init__(parent)

        self._editor_host = editor_host
        self.file_path:    str | None = None
        self.original_text: str       = ""
        self._tamanho_fonte: int      = _fonte_padrao()
        self._encoding: str           = 'utf-8'
        self._salvando_internamente: bool = False
        self._caminho_projeto: str | None = None

        # Cores do caderno (independentes do tema da IDE)
        self._cor_fundo = FUNDO_PAPEL
        self._cor_pauta = COR_PALTA_PAPEL
        self._cor_texto = COR_TEXTO_PAPEL
        self._tab_tamanho: int | None = None
        self._preferencias_editor: dict = {}
        self._usar_espacos = False
        self._destacar_linha_ativo = True
        self._mostrar_numeros_linha = True
        self._auto_indent_ativo = True
        self._quebra_automatica_ativa = True

        self.estado       = EstadoEditor()
        self.metricas     = MetricasEditor(self)
        self.auto_indent  = AutoIndentacao(self)
        self.area_numeros = AreaNumerosLinhaHen(self)
        self._regua_erros = ReguaErros(self)
        self._regua_erros.show()

        tema_inicial = tema if tema else tema_global().dados()

        self._realce        = RealceSintaxePython(self.document(), tema_inicial)
        self._autocomplete  = GerenciadorAutocompleteHen(self)
        self._popup_quick_fix = PopupQuickFix(self)
        self._ir_definicao  = IrParaDefinicao(self)
        self._find_refs     = FindReferences(self)
        self._multi_cursor  = GerenciadorMultiplosCursores(self)
        self._fold_regions: list = []  # list[FoldRegion] — gerenciado por _EditorDobramentoMixin
        self._lens_overlay     = _CodeLensOverlay(self)
        self._cursor_mgr       = _GerenciadorCursorPersonalizado(self)

        self._erros_lint:      dict = {}
        self._erros_imports:   dict = {}
        self._mensagens_erros: dict = {}

        self._validador_imports = ValidadorImports(self)
        self._validador_imports.erros_detectados.connect(self._ao_erros_imports)

        self._carregar_cores_caderno()  # Item-5: restaura cores salvas
        self._configurar()
        self._configurar_tema(tema_inicial)

        # ============== barra de informação
        self._barra_status = BarraStatus(self)
        self._painel_busca = PainelBuscaSubstituicao(self)



    # ══════════════════════════════════════════════════════════════════
    # Configuração
    # ══════════════════════════════════════════════════════════════════

    # ⚠️  função grande (68 linhas)
    def _configurar(self): # Adiciona no final do método _configurar():
        self.setFocusPolicy(Qt.ClickFocus)  # ← só recebe foco quando CLICADO, não automaticamente
        self._aplicar_fonte()
        self._wrap_caderno_ativo = False
        try:
            from CONFIGURA_.gerenciador_configurar import config_global
            wrap_padrao = config_global().obter("editor", "wrap_linha", False)
            if self._preferencias_editor.get("wrap_linha", wrap_padrao):
                self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
                self._wrap_caderno_ativo = True
            else:
                self.setLineWrapMode(QPlainTextEdit.NoWrap)
        except Exception:
            if self._preferencias_editor.get("wrap_linha", False):
                self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
                self._wrap_caderno_ativo = True
            else:
                self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.viewport().setMouseTracking(True)
        self.blockCountChanged.connect(self.metricas.atualizar_margem)
        self.updateRequest.connect(self._atualizar_area_numeros)

        self.cursorPositionChanged.connect(self._destacar_linha_atual)
        self.cursorPositionChanged.connect(self.area_numeros.update)
        self.metricas.atualizar_margem()

        # Editor_Hen — sem outline, sem handle
        self._float_menu = _FloatHenMenu(self)
        self._sincronizar_limite_wrap()
        self.area_numeros.code_lens_clicado.connect(self._find_refs.buscar_com_arquivo)
        # Overlay de pautas sobre o gutter (linhas de ponta a ponta)
        self._pauta_gutter_overlay = _PautaGutterOverlay(self)
        self.area_numeros.setVisible(self._mostrar_numeros_linha)
        self._destacar_linha_atual()
        # O diff Git é aberto somente pelo botão "Antes e depois" da barra
        # de status. Não recalcular ao salvar, abrir ou trocar de arquivo.

        # Sticky scroll
        self._sticky = StickyScroll(self)

        # 8.2 — Barra de salto rápido flutuante
        self._barra_salto = _BarraSalto(self)
        self._barra_salto.posicionar()

        # _ScrollBarFold removido — não necessário no Editor Caderno (.hen)

        # Debounce 80 ms para checar tooltip/quick-fix de erro.
        # Sem debounce, mouseMoveEvent chamava _checar_tooltip_erro() a cada
        # pixel — que por sua vez chama modulo_em_venv() (I/O no disco) e
        # emitia Signals Qt que re-renderizavam o painel de Saída dezenas de
        # vezes por segundo, afogando o loop de eventos até o app travar.
        self._pos_mouse_tooltip = None
        self._timer_checar_tooltip = QTimer()
        self._timer_checar_tooltip.setSingleShot(True)
        self._timer_checar_tooltip.setInterval(80)
        self._timer_checar_tooltip.timeout.connect(
            lambda: self._pos_mouse_tooltip is not None
                    and self._checar_tooltip_erro(self._pos_mouse_tooltip)
        )

        # Regua de diagnosticos — atualiza posicao do cursor em tempo real
        self.cursorPositionChanged.connect(self._regua_erros.update)

        # Tags de Comentário hen — minimiza o código (#al:/#al;/#:) quando a
        # linha não está em foco; só o realce Python entende esses métodos.
        self.cursorPositionChanged.connect(self._atualizar_linha_cursor_tag)
        # R6-03: debounce 60ms — selectionChanged dispara para CADA linha
        # do gesto de seleção. Sem debounce, _atualizar_selecao_tag() chama
        # rehighlightBlock() por cada linha selecionada na UI thread, congelando
        # a IDE ao selecionar arquivos grandes (Ctrl+A, Shift+Click em 300+ linhas).
        # 60ms: agrupa toda a sequência de eventos num único rehighlight ao final.
        self._timer_selecao_tag = QTimer()
        self._timer_selecao_tag.setSingleShot(True)
        self._timer_selecao_tag.setInterval(60)
        self._timer_selecao_tag.timeout.connect(self._atualizar_selecao_tag)
        self.selectionChanged.connect(self._timer_selecao_tag.start)

        # Lint removido — Editor Caderno (.hen) não analisa sintaxe Python
        self._selecoes_lint: list = []
        self._signals_lint = None                      # _SinaisLint do _RunnableLint ativo (ou None)
        self._signals_diff_gutter = None               # _SinaisDiffGutter do _RunnableDiffGutter ativo (ou None)

        # Marca a linha e o instante da última edição de texto. Usado pelo
        # quick-fix (ver _avaliar_e_mostrar_quick_fix) pra nunca aparecer
        # sozinho na linha que o usuário ACABOU de digitar — um erro
        # "undefined name" enquanto a palavra ainda está incompleta (ex.:
        # 'pr' no meio de digitar 'print(') é real pro lint naquele
        # instante, mas é ruído: o usuário não terminou de escrever ainda.
        self._ultima_linha_editada = -1
        self._ultimo_edit_ts       = 0.0
        self.textChanged.connect(self._marcar_edicao)

        # IMP-09 — realce de ocorrências da seleção atual (debounced 300 ms)
        self._selecoes_realce: list = []
        self._timer_realce = QTimer()
        self._timer_realce.setSingleShot(True)
        self._timer_realce.setInterval(300)
        self._timer_realce.timeout.connect(self._realcar_ocorrencias)
        self.cursorPositionChanged.connect(self._timer_realce.start)

        # Quick-fix por teclado: equivalente ao hover do mouse, mas
        # disparado quando o cursor de TEXTO fica parado numa linha com
        # erro — cobre quem navega só pelo teclado (setas, Home/End, F12
        # etc.) e nunca passa o mouse sobre a linha. Debounced pra não
        # abrir/fechar o popup a cada tecla enquanto o cursor está em
        # trânsito. Ctrl+. (ver editor_acoes.py) abre na hora, sem esperar.
        self._timer_quick_fix_teclado = QTimer()
        self._timer_quick_fix_teclado.setSingleShot(True)
        self._timer_quick_fix_teclado.setInterval(450)
        self._timer_quick_fix_teclado.timeout.connect(self._checar_quick_fix_por_cursor)
        self.cursorPositionChanged.connect(self._timer_quick_fix_teclado.start)

    def _destacar_linha_atual(self):
        """Destaca a linha do cursor sem remover outros realces do editor."""
        from PySide6.QtGui import QTextCharFormat, QTextFormat, QBrush

        marcador = QTextFormat.UserProperty + 102
        preservar = [
            selecao for selecao in self.extraSelections()
            if not selecao.format.property(marcador)
        ]
        if not self._destacar_linha_ativo:
            self.setExtraSelections(preservar)
            return

        selecao_linha = QTextEdit.ExtraSelection()
        formato = QTextCharFormat()
        cor = getattr(
            self,
            "_cor_linha_ativa",
            QColor(getattr(self, "_cor_fundo", "#141414")),
        )
        formato.setBackground(QBrush(QColor(cor)))
        formato.setProperty(QTextFormat.FullWidthSelection, True)
        formato.setProperty(marcador, True)
        selecao_linha.format = formato
        selecao_linha.cursor = self.textCursor()
        selecao_linha.cursor.clearSelection()

        self.setExtraSelections([selecao_linha] + preservar)

    def _realcar_ocorrencias(self):
        """Realça as ocorrências da palavra que está sob o cursor.

        O realce usa um marcador próprio para não apagar a linha atual,
        diagnósticos do lint ou hunks do diff quando as seleções extras são
        atualizadas por outras partes do editor.
        """
        from PySide6.QtGui import (
            QTextCharFormat,
            QTextCursor,
            QTextFormat,
            QBrush,
        )

        marcador = QTextFormat.UserProperty + 103
        preservar = [
            selecao for selecao in self.extraSelections()
            if not selecao.format.property(marcador)
        ]

        cursor_atual = self.textCursor()
        palavra_cursor = QTextCursor(cursor_atual)
        if not palavra_cursor.hasSelection():
            palavra_cursor.select(QTextCursor.WordUnderCursor)
        termo = palavra_cursor.selectedText()

        # Não cria realces para pontuação, espaços ou palavras muito curtas.
        # Em particular, isso evita pintar o documento inteiro ao parar sobre
        # um caractere comum.
        if not termo or not termo.strip() or len(termo) < 2:
            self._selecoes_realce = []
            self.setExtraSelections(preservar)
            return

        texto = self.document().toPlainText()
        posicao_cursor = cursor_atual.position()
        novas = []
        inicio = texto.find(termo)
        # Não percorre o documento inteiro para termos muito frequentes.
        # Esse realce é apenas visual e não pode congelar arquivos grandes.
        limite_ocorrencias = 250

        while inicio >= 0 and len(novas) < limite_ocorrencias:
            fim = inicio + len(termo)
            selecao = QTextEdit.ExtraSelection()
            formato = QTextCharFormat()
            cor = QColor("#D97706" if inicio <= posicao_cursor <= fim
                          else "#60A5FA")
            cor.setAlpha(75 if inicio <= posicao_cursor <= fim else 45)
            formato.setBackground(QBrush(cor))
            formato.setProperty(marcador, True)
            selecao.format = formato
            selecao.cursor = QTextCursor(self.document())
            selecao.cursor.setPosition(inicio)
            selecao.cursor.setPosition(fim, QTextCursor.KeepAnchor)
            novas.append(selecao)
            inicio = texto.find(termo, fim)

        self._selecoes_realce = novas
        self.setExtraSelections(preservar + novas)

    def _atualizar_linha_cursor_tag(self):
        """Avisa o realce (se for Python) qual linha deve mostrar por
        completo o código das Tags de Comentário (#al:/#al;/#:)."""
        if hasattr(self._realce, 'definir_linha_cursor_tag'):
            self._realce.definir_linha_cursor_tag(self.textCursor().blockNumber())

    def _atualizar_selecao_tag(self):
        """Avisa o realce (se for Python) qual intervalo de linhas está
        selecionado, pra também mostrar o código das Tags de Comentário."""
        if not hasattr(self._realce, 'definir_selecao_tag'):
            return
        cursor = self.textCursor()
        if cursor.hasSelection():
            doc = self.document()
            bloco_ini = doc.findBlock(cursor.selectionStart()).blockNumber()
            bloco_fim = doc.findBlock(cursor.selectionEnd()).blockNumber()
        else:
            bloco_ini = bloco_fim = -1
        self._realce.definir_selecao_tag(bloco_ini, bloco_fim)

    def abrir_busca(self):
        if getattr(self, '_painel_busca', None):
            self._painel_busca.abrir_busca()

    def _ao_buscar_inline(self, termo: str):
        if not termo:

            return

        if self._painel_busca:
            self._painel_busca._campo_busca.setText(termo)
            self._painel_busca._buscar()

    def _ao_buscar_inline_anterior(self):
        if self._painel_busca:
            self._painel_busca._buscar_anterior()

    def _ao_buscar_projeto(self, termo: str):
        if hasattr(self, '_outline'):
            self._outline._input_busca.setText(termo)

    def _ao_buscar_lembrar(self, termo: str):
        if hasattr(self, '_outline'):
            self._outline._input_busca.setText(termo)

    def _aplicar_fonte(self): # setFont() sozinho é sobrescrito pelo stylesheet aplicado pelo # gerenciador_configurar. Solução: atualizar font-size diretamente # no stylesheet do próprio widget (mesma abordagem do gerenciador).
        tamanho = self._tamanho_fonte
        ss = self.styleSheet() or ""
        ss = _re.sub(r"\bfont-size\s*:[^;]+;", "", ss)
        bloco = _re.search(r'(\w[\w:>\s#.]*)\s*\{([^}]*)\}', ss)
        if bloco:
            ss = _re.sub(
                r'(\w[\w:>\s#.]*)\s*\{([^}]*)\}',
                lambda m: f"{m.group(1)} {{ {m.group(2).strip()} "
                          f"font-size: {tamanho}pt; }}",
                ss
            )
        else:
            ss = ss + f" font-size: {tamanho}pt;"
        self.setFont(QFont(FONTE_EDITOR, tamanho))  # fallback para áreas sem stylesheet
        self.setStyleSheet(ss)
        if hasattr(self, "metricas"):
            self.metricas.atualizar_margem()

    # 💡 cor_opc = Literal["#aeafad"] ← defina os valores válidos
    def configurar_cursor(self, forma: str, largura: int, piscar: bool, estilo: str, cor: str = "#aeafad"):
        """Configura forma, piscar e cor do cursor. Chamado pelo gerenciador_configurar."""
        # Sempre delega — gerenciador aplica cursor_cor universal (setCursorWidth(0) + custom draw)
        self._cursor_mgr.configurar(forma, largura, piscar, estilo, cor)

    def _configurar_tema(self, tema: dict):
        # Editor_Hen — ignora tema da IDE; usa sempre cores do caderno
        self._aplicar_cores_caderno()

    def _aplicar_cores_caderno(self):
        """Aplica as cores do caderno: fundo claro, texto escuro, gutter = fundo."""
        from PySide6.QtGui import QPalette
        self.setStyleSheet(f"""
            QPlainTextEdit {{
                background-color: {self._cor_fundo};
                color: {self._cor_texto};
                selection-background-color: #C8D8E8;
                border: none;
            }}
        """)
        # 4 camadas para vencer o tema escuro da IDE
        pal = self.viewport().palette()
        pal.setColor(QPalette.Base, QColor(self._cor_fundo))
        pal.setColor(QPalette.Text, QColor(self._cor_texto))
        self.viewport().setPalette(pal)
        self.viewport().setAutoFillBackground(True)
        self.viewport().setStyleSheet(
            f"background-color: {self._cor_fundo}; color: {self._cor_texto};"
        )
        self._cor_linha_ativa        = QColor(self._cor_fundo)
        self._cor_numero_linha       = QColor(self._cor_pauta)
        self._cor_numero_linha_ativo = QColor("#7070A0")
        self.area_numeros.cor_texto       = self._cor_numero_linha
        self.area_numeros.cor_texto_ativo = self._cor_numero_linha_ativo
        self.area_numeros.cor_fundo       = QColor(self._cor_fundo)
        self.viewport().update()
        self.area_numeros.update()
        # Item-9: cursor usa sempre COR_GUTER_CURSOR — não lê o tema da IDE
        if hasattr(self, '_cursor_mgr'):
            self._cursor_mgr._cor_hex = COR_GUTER_CURSOR
        self._aplicar_tab_tamanho()

    def _arquivo_cores_caderno(self) -> str:
        """Caminho das preferências próprias do Editor_Hen."""
        try:
            from _APPDATA_ import appdata
            pasta = appdata.estado_editor_hen
        except Exception:
            pasta = os.path.join(PASTA_APPDATA, "estado_editor", "estado_editor_hen")
        os.makedirs(pasta, exist_ok=True)
        return os.path.join(pasta, "preferencias.json")

    def _carregar_cores_caderno(self):
        """Carrega as preferências próprias do Editor_Hen do AppData."""
        arq = self._arquivo_cores_caderno()
        if not os.path.isfile(arq):
            return
        try:
            with open(arq, encoding="utf-8") as arquivo:
                dados = json.load(arquivo)
            self._preferencias_editor = dados
            if "fundo" in dados: self._cor_fundo = dados["fundo"]
            if "texto" in dados: self._cor_texto = dados["texto"]
            if "pauta" in dados: self._cor_pauta = dados["pauta"]
            if "tab_tamanho" in dados:
                self._tab_tamanho = max(1, min(16, int(dados["tab_tamanho"])))
            self._usar_espacos = bool(dados.get("usar_espacos", False))
            self._destacar_linha_ativo = bool(dados.get("destacar_linha", True))
            self._mostrar_numeros_linha = bool(dados.get("numeros_linha", True))
            self._auto_indent_ativo = bool(dados.get("auto_indent", True))
            self._quebra_automatica_ativa = bool(
                dados.get("quebra_automatica", True)
            )
            if "tamanho_fonte" in dados:
                self._tamanho_fonte = max(6, min(72, int(dados["tamanho_fonte"])))
        except Exception:
            pass

    def _salvar_cores_caderno(self):
        """Persiste todas as preferências próprias do editor em JSON."""
        dados = {
            "fundo": self._cor_fundo,
            "texto": self._cor_texto,
            "pauta": self._cor_pauta,
            "tab_tamanho": self._tab_tamanho or 2,
            "usar_espacos": self._usar_espacos,
            "tamanho_fonte": self._tamanho_fonte,
            "wrap_linha": self._wrap_caderno_ativo,
            "destacar_linha": self._destacar_linha_ativo,
            "numeros_linha": self._mostrar_numeros_linha,
            "auto_indent": self._auto_indent_ativo,
            "quebra_automatica": self._quebra_automatica_ativa,
        }
        try:
            caminho = self._arquivo_cores_caderno()
            temporario = caminho + ".tmp"
            with open(temporario, "w", encoding="utf-8") as arquivo:
                json.dump(dados, arquivo, indent=2, ensure_ascii=False)
            os.replace(temporario, caminho)
        except Exception:
            pass

    def _texto_tab(self) -> str:
        """Retorna o conteúdo que deve ser inserido por um Tab."""
        return " " * max(1, int(self._tab_tamanho or 2))

    def _aplicar_tab_tamanho(self):
        tamanho = max(1, min(16, int(self._tab_tamanho or 2)))
        self._tab_tamanho = tamanho
        try:
            self.setTabStopDistance(
                float(self.fontMetrics().horizontalAdvance(" ") * tamanho)
            )
        except (AttributeError, TypeError):
            pass

    def definir_tab_tamanho(self, tamanho: int):
        """Atualiza e persiste a largura lógica de Tab do Editor_Hen."""
        self._tab_tamanho = max(1, min(16, int(tamanho)))
        self._aplicar_tab_tamanho()
        self._salvar_cores_caderno()

    def aplicar_preferencias_locais(self):
        """Reaplica as preferências do menu após a configuração global."""
        if not self._preferencias_editor:
            return

        if "tamanho_fonte" in self._preferencias_editor:
            self._tamanho_fonte = max(6, min(72, int(
                self._preferencias_editor["tamanho_fonte"]
            )))
            self._aplicar_fonte()

        if "wrap_linha" in self._preferencias_editor:
            self._wrap_caderno_ativo = bool(
                self._preferencias_editor["wrap_linha"]
            )
            self.setLineWrapMode(
                QPlainTextEdit.WidgetWidth
                if self._wrap_caderno_ativo
                else QPlainTextEdit.NoWrap
            )

        self._aplicar_tab_tamanho()
        self._destacar_linha_atual()
        self.area_numeros.setVisible(self._mostrar_numeros_linha)
        self.area_numeros.update()
        if hasattr(self, "_float_menu"):
            self._float_menu.atualizar_controles()

    def _salvar_preferencia(self, nome: str, valor):
        self._preferencias_editor[nome] = valor
        self._salvar_cores_caderno()

    def definir_usar_espacos(self, ativo: bool):
        self._usar_espacos = bool(ativo)
        self._salvar_preferencia("usar_espacos", self._usar_espacos)

    def definir_tamanho_fonte(self, tamanho: int):
        self._tamanho_fonte = max(6, min(72, int(tamanho)))
        self._aplicar_fonte()
        self._salvar_preferencia("tamanho_fonte", self._tamanho_fonte)

    def definir_wrap_linha(self, ativo: bool):
        self._wrap_caderno_ativo = bool(ativo)
        self.setLineWrapMode(
            QPlainTextEdit.WidgetWidth
            if self._wrap_caderno_ativo
            else QPlainTextEdit.NoWrap
        )
        self._sincronizar_limite_wrap()
        self._salvar_preferencia("wrap_linha", self._wrap_caderno_ativo)

    def definir_destacar_linha(self, ativo: bool):
        self._destacar_linha_ativo = bool(ativo)
        self._destacar_linha_atual()
        self._salvar_preferencia("destacar_linha", self._destacar_linha_ativo)

    def definir_numeros_linha(self, ativo: bool):
        self._mostrar_numeros_linha = bool(ativo)
        self.area_numeros.setVisible(self._mostrar_numeros_linha)
        self.area_numeros.update()
        self._salvar_preferencia("numeros_linha", self._mostrar_numeros_linha)

    def definir_auto_indent(self, ativo: bool):
        self._auto_indent_ativo = bool(ativo)
        self._salvar_preferencia("auto_indent", self._auto_indent_ativo)

    def definir_quebra_automatica(self, ativo: bool):
        self._quebra_automatica_ativa = bool(ativo)
        self._salvar_preferencia(
            "quebra_automatica", self._quebra_automatica_ativa
        )

    def atualizar_tema(self, tema: dict):
        # Editor_Hen: ignora tema da IDE — mantém cores do caderno
        pass

    def _trocar_realce_por_extensao(self, caminho: str):
        # O Editor_Hen nunca troca para um realce de outra linguagem.
        if os.path.splitext(caminho)[1].lower() != ".hen":
            return
        self._realce.setDocument(None)
        from .Funcionalidades._realce_hen import HighlighterHen
        self._realce = HighlighterHen(self.document())

    def _marcar_edicao(self):
        """Registra em qual linha e quando a última edição de texto
        aconteceu — usado por _avaliar_e_mostrar_quick_fix pra não abrir o
        popup em cima de uma palavra que o usuário ainda está digitando."""
        self._ultima_linha_editada = self.textCursor().blockNumber() + 1
        self._ultimo_edit_ts       = time.monotonic()

    def _lint_rapido(self):
        """Limpa diagnósticos; o módulo de lint não faz parte do editor."""
        self._erros_lint.clear()
        self._mensagens_erros.clear()
        self._selecoes_lint = []
        self.setExtraSelections([])
        self._atualizar_gutter_erros()

    def _aplicar_resultados_lint(self, erros: dict, mensagens: dict):
        """Recebe resultados do _ThreadLint e aplica na UI (roda na UI thread)."""
        from PySide6.QtGui import QTextCharFormat, QColor, QTextCursor, QTextFormat
        self._mensagens_erros.update(mensagens)
        self._selecoes_lint = []
        for linha, valor in erros.items():
            tipo = valor[0] if isinstance(valor, tuple) else valor
            bloco = self.document().findBlockByNumber(linha - 1)
            if not bloco.isValid():
                continue
            sel = QTextEdit.ExtraSelection()
            fmt = QTextCharFormat()
            fmt.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            fmt.setUnderlineColor(QColor("#e05252") if tipo == "error" else QColor("#e5c07b"))
            fmt.setProperty(QTextFormat.UserProperty + 100, True)
            sel.format = fmt
            sel.cursor = QTextCursor(bloco)
            sel.cursor.select(QTextCursor.LineUnderCursor)
            self._selecoes_lint.append(sel)
        # Aplica lint preservando waves do ValidadorImports e demais seleções
        from PySide6.QtGui import QTextFormat as _QTF
        _MARKER = _QTF.UserProperty + 100
        _preservar = [
            s for s in self.extraSelections()
            if s.format.underlineStyle() != QTextCharFormat.WaveUnderline
            or not s.format.property(_MARKER)
        ]
        self.setExtraSelections(_preservar + self._selecoes_lint)
        self._erros_lint = erros
        self._atualizar_gutter_erros()
        self._destacar_linha_atual()

    # ⚠️  except genérico vazio
    def _lint_pyflakes(self, codigo: str) -> dict:
        erros = {}
        try:
            import ast as _ast
            from pyflakes.checker import Checker
            from pyflakes import messages as pf_msgs
            tree = compile(codigo, "<editor>", "exec", _ast.PyCF_ONLY_AST)
            checker = Checker(tree, "<editor>")
            for msg in checker.messages:
                linha = msg.lineno
                try:
                    texto = msg.message % msg.message_args
                except Exception:
                    texto = str(msg)
                self._mensagens_erros[linha] = texto
                if isinstance(msg, (pf_msgs.UndefinedName, pf_msgs.UndefinedLocal)):
                    erros[linha] = "error"
                else:
                    erros.setdefault(linha, "warning")
        except ImportError:
            pass
        except Exception:
            pass

        return erros

    # ══════════════════════════════════════════════════════════════════
    # Eventos de mouse
    # ══════════════════════════════════════════════════════════════════

    def mousePressEvent(self, event):
        # Dismissal explícito do PopupQuickFix: qualquer clique dentro do
        # editor fecha o popup de import/instalar que estiver aberto. Um
        # clique no próprio botão do popup nunca chega aqui — o popup é uma
        # janela separada e recebe o evento diretamente.
        if self._popup_quick_fix.isVisible():
            self._popup_quick_fix.fechar()

        if self._multi_cursor.ao_click(event):

            return

        # Ctrl+Click em .hen → navegar [[wikilink]] (tem prioridade sobre ir_definicao)
        if (event.button() == Qt.LeftButton
                and event.modifiers() == Qt.ControlModifier
                and self._eh_hen()):
            if self._navegar_wikilink_hen(event.pos()):
                return

        # Ctrl+Click sobre URL/caminho genérico — tem prioridade sobre ir_definicao,
        # que consome TODO Ctrl+Click (mesmo sem achar definição) e nunca devolveria
        # a vez pra esse passo se viesse depois.
        if (event.button() == Qt.LeftButton
                and event.modifiers() == Qt.ControlModifier
                and self._navegar_caminho_generico(event.pos())):

            return

        if self._ir_definicao.ao_click_mouse(event):

            return

        if event.button() == Qt.LeftButton:
            if self._lens_overlay.checar_clique(event.pos()):

                return

        self._autocomplete.fechar()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._multi_cursor.ao_mover_coluna(event.pos()):

            return

        self._ir_definicao.ao_mover_mouse(event)
        self._lens_overlay.checar_hover(event.pos())
        # Debounce: armazena posição e só checa tooltip após 80ms parado.
        # Chamar direto causava I/O de disco + Signals Qt a cada pixel.
        self._pos_mouse_tooltip = event.pos()
        self._timer_checar_tooltip.start()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self._multi_cursor.finalizar_arrasto_coluna():
                # Ctrl+Alt click ou drag: não propagar para o Qt para que o cursor
                # principal não seja sobrescrito pelo comportamento padrão de release.

                return

        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        """Ctrl + roda do mouse → zoom (aumenta/diminui fonte do editor,
        que já redimensiona a calha/régua via metricas.atualizar_margem())."""
        if event.modifiers() == Qt.ControlModifier:
            if event.angleDelta().y() > 0:
                self.aumentar_fonte()
            elif event.angleDelta().y() < 0:
                self.diminuir_fonte()

            event.accept()

            return

        super().wheelEvent(event)

    def leaveEvent(self, event):
        self._ir_definicao._limpar_destaque_hover()

    def _nivel_recuo(self, texto: str) -> int:
        """Mede recuo em colunas usando a largura configurada do Tab."""
        largura_tab = max(1, int(self._tab_tamanho or 4))
        expandido = texto.expandtabs(largura_tab)
        sem_recuo = texto.lstrip(" \t").expandtabs(largura_tab)
        return len(expandido) - len(sem_recuo)

    def _recuo_da_linha(self, bloco=None) -> str:
        bloco = bloco or self.textCursor().block()
        return bloco.text()[:len(bloco.text()) - len(bloco.text().lstrip(" \t"))]

    def _mover_para_primeiro_caractere(self, manter_selecao: bool):
        cursor = self.textCursor()
        linha = cursor.block().text()
        inicio = len(linha) - len(linha.lstrip(" \t"))
        destino = cursor.block().position() + inicio
        modo = QTextCursor.KeepAnchor if manter_selecao else QTextCursor.MoveAnchor
        cursor.setPosition(destino, modo)
        self.setTextCursor(cursor)

    def _indentar_selecao(self, cursor: QTextCursor, remover: bool = False):
        """Indenta todas as linhas selecionadas sem substituir o conteúdo.

        O comportamento padrão do QPlainTextEdit para Tab troca a seleção
        inteira por um único caractere ``\t``. No editor isso é destrutivo,
        principalmente depois de Ctrl+A. Aqui o recuo é aplicado no início
        de cada bloco e a seleção original é reconstruída ao final.
        """
        inicio = min(cursor.selectionStart(), cursor.selectionEnd())
        fim = max(cursor.selectionStart(), cursor.selectionEnd())
        documento = self.document()

        primeiro_cursor = QTextCursor(documento)
        primeiro_cursor.setPosition(inicio)
        primeiro_cursor.movePosition(QTextCursor.StartOfBlock)
        primeiro_bloco = primeiro_cursor.block()

        ultimo_cursor = QTextCursor(documento)
        ultimo_cursor.setPosition(fim)
        # Uma seleção que termina exatamente no começo de uma linha não
        # inclui essa última linha.
        if fim > inicio and ultimo_cursor.positionInBlock() == 0:
            ultimo_cursor.setPosition(fim - 1)
        ultimo_bloco = ultimo_cursor.block()

        blocos = []
        bloco = primeiro_bloco
        while bloco.isValid():
            blocos.append(bloco)
            if bloco == ultimo_bloco:
                break
            bloco = bloco.next()

        if not blocos:
            return

        # Guardamos as posições antes de editar: as posições dos blocos
        # posteriores mudam quando um recuo é inserido/removido.
        alteracoes = []
        for bloco in blocos:
            texto = bloco.text()
            if remover:
                if texto.startswith("\t"):
                    delta = -1
                else:
                    espacos = len(texto) - len(texto.lstrip(" "))
                    delta = -min(self._tab_tamanho or 4, espacos)
            else:
                delta = len(self._texto_tab())
            alteracoes.append((bloco.position(), delta))

        documento_cursor = QTextCursor(documento)
        documento_cursor.beginEditBlock()
        try:
            # Editar de baixo para cima mantém as posições dos blocos ainda
            # não processados estáveis.
            for bloco, (_, delta) in zip(reversed(blocos), reversed(alteracoes)):
                linha_cursor = QTextCursor(bloco)
                linha_cursor.setPosition(bloco.position())
                if remover:
                    quantidade = -delta
                    if quantidade:
                        linha_cursor.setPosition(
                            bloco.position() + quantidade,
                            QTextCursor.KeepAnchor,
                        )
                        linha_cursor.removeSelectedText()
                else:
                    linha_cursor.insertText(self._texto_tab())
        finally:
            documento_cursor.endEditBlock()

        def posicao_apos_edicao(posicao):
            return posicao + sum(
                delta for inicio_bloco, delta in alteracoes
                if inicio_bloco < posicao
            )

        novo_anchor = posicao_apos_edicao(cursor.anchor())
        novo_position = posicao_apos_edicao(cursor.position())
        novo_cursor = QTextCursor(documento)
        novo_cursor.setPosition(novo_anchor)
        novo_cursor.setPosition(novo_position, QTextCursor.KeepAnchor)
        self.setTextCursor(novo_cursor)

    def _fim_regiao_dobravel(self, inicio):
        """Calcula o último filho indentado de um cabeçalho .hen."""
        if not inicio or not inicio.isValid():
            return None
        recuo_inicio = self._nivel_recuo(inicio.text())
        bloco = inicio.next()
        while bloco.isValid() and not bloco.text().strip():
            bloco = bloco.next()
        if not bloco.isValid() or self._nivel_recuo(bloco.text()) <= recuo_inicio:
            return None

        fim = bloco
        bloco = bloco.next()
        while bloco.isValid():
            if bloco.text().strip() and self._nivel_recuo(bloco.text()) <= recuo_inicio:
                break
            fim = bloco
            bloco = bloco.next()
        return fim

    def _regiao_dobravel(self, inicio):
        for regiao in getattr(self, "_fold_regions", []):
            if regiao.start_block == inicio:
                return regiao
        fim = self._fim_regiao_dobravel(inicio)
        if fim is None:
            return None
        regiao = FoldRegion(inicio, fim)
        self._fold_regions.append(regiao)
        return regiao

    def _definir_visibilidade_regiao(self, regiao, visivel: bool):
        bloco = regiao.start_block.next()
        while bloco.isValid():
            bloco_numero = bloco.blockNumber()
            if bloco_numero > regiao.end_block.blockNumber():
                break
            bloco.setVisible(visivel)
            bloco = bloco.next()
        regiao.collapsed = not visivel
        documento = self.document()
        documento.markContentsDirty(
            regiao.start_block.position(),
            max(1, regiao.end_block.position() + regiao.end_block.length()
                - regiao.start_block.position()),
        )
        self._refresh_layout()
        self.area_numeros.update()
        self.viewport().update()

    def toggle_dobramento(self, linha: int):
        """Alterna a região cujo cabeçalho está na linha 1-based."""
        bloco = self.document().findBlockByNumber(max(0, int(linha) - 1))
        regiao = self._regiao_dobravel(bloco)
        if regiao is None:
            return
        self._definir_visibilidade_regiao(regiao, regiao.collapsed)

    def recolher_bloco(self, alvo=None):
        """Recolhe o cabeçalho atual ou um QTextBlock informado."""
        if alvo is None or isinstance(alvo, int):
            bloco = self.document().findBlockByNumber(
                self.textCursor().blockNumber() if alvo is None else max(0, alvo - 1)
            )
        else:
            bloco = alvo
        regiao = self._regiao_dobravel(bloco)
        if regiao is not None and not regiao.collapsed:
            self._definir_visibilidade_regiao(regiao, False)

    def expandir_bloco(self, alvo=None):
        """Expande a região atual, inclusive quando o cursor está num filho."""
        bloco = alvo if alvo is not None and not isinstance(alvo, int) else (
            self.document().findBlockByNumber(
                self.textCursor().blockNumber() if alvo is None else max(0, alvo - 1)
            )
        )
        candidato = None
        for regiao in getattr(self, "_fold_regions", []):
            if regiao.start_block == bloco or (
                    regiao.collapsed
                    and regiao.start_block.blockNumber() <= bloco.blockNumber()
                    <= regiao.end_block.blockNumber()):
                candidato = regiao
                break
        if candidato is None:
            candidato = self._regiao_dobravel(bloco)
        if candidato is not None and candidato.collapsed:
            self._definir_visibilidade_regiao(candidato, True)

    def recolher_tudo(self):
        regioes = []
        bloco = self.document().firstBlock()
        while bloco.isValid():
            regiao = self._regiao_dobravel(bloco)
            if regiao is not None:
                regioes.append(regiao)
            bloco = bloco.next()
        for regiao in sorted(regioes, key=lambda item: item.start_block.blockNumber(),
                             reverse=True):
            self._definir_visibilidade_regiao(regiao, False)

    def expandir_tudo(self):
        for regiao in getattr(self, "_fold_regions", []):
            if regiao.collapsed:
                self._definir_visibilidade_regiao(regiao, True)

    def duplicar_linha(self):
        """Duplica a linha atual e mantém a coluna do cursor."""
        cursor = self.textCursor()
        bloco = cursor.block()
        texto = bloco.text()
        coluna = cursor.positionInBlock()

        cursor.beginEditBlock()
        fim_bloco = QTextCursor(bloco)
        fim_bloco.movePosition(QTextCursor.EndOfBlock)
        fim_bloco.insertText("\n" + texto)
        cursor.endEditBlock()

        novo = self.document().findBlockByNumber(bloco.blockNumber() + 1)
        novo_cursor = QTextCursor(novo)
        novo_cursor.movePosition(
            QTextCursor.NextCharacter,
            QTextCursor.MoveAnchor,
            min(coluna, novo.length() - 1),
        )
        self.setTextCursor(novo_cursor)

    def keyPressEvent(self, event):
        # O popup recebe Enter/Tab/Esc/setas antes das regras especiais
        # do caderno. Caracteres normais seguem para o QPlainTextEdit.
        if self._autocomplete.ao_teclar(event):
            return

        if event.key() == Qt.Key_Home and not (
                event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier)):
            self._mover_para_primeiro_caractere(
                bool(event.modifiers() & Qt.ShiftModifier)
            )
            event.accept()
            return

        recuo_para_nova_linha = None
        if (self._auto_indent_ativo
                and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and not event.modifiers()):
            recuo_para_nova_linha = self._recuo_da_linha()

        # Tab com seleção deve indentar linha a linha. Sem este tratamento,
        # o QPlainTextEdit substitui Ctrl+A por um único caractere de tab.
        if (event.key() in (Qt.Key_Tab, Qt.Key_Backtab)
                and not (event.modifiers() & (
                    Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))):
            cursor_selecao = self.textCursor()
            if cursor_selecao.hasSelection():
                self._indentar_selecao(
                    cursor_selecao,
                    remover=(
                        event.key() == Qt.Key_Backtab
                        or bool(event.modifiers() & Qt.ShiftModifier)
                    ),
                )
                event.accept()
                return

            # Quando configurado, um Tab sem seleção insere espaços reais.
            # O modo padrão continua inserindo o caractere TAB.
            if event.key() == Qt.Key_Tab and self._usar_espacos:
                cursor_tab = self.textCursor()
                cursor_tab.insertText(self._texto_tab())
                self.setTextCursor(cursor_tab)
                event.accept()
                return

        # Bloco de arquivo: Enter no cabeçalho já abre a primeira linha
        # indentada. O cabeçalho continua sendo uma linha normal do caderno.
        if (event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and not event.modifiers()):
            cursor_arquivo = self.textCursor()
            linha_arquivo = cursor_arquivo.block().text()
            nome_arquivo = nome_do_cabecalho(
                linha_arquivo,
                aceitar_sem_dois_pontos=True,
            )
            if nome_arquivo is not None:
                if not linha_arquivo.rstrip().endswith(":"):
                    cursor_arquivo.movePosition(QTextCursor.EndOfLine)
                    cursor_arquivo.insertText(":")
                cursor_arquivo.movePosition(QTextCursor.EndOfLine)
                cursor_arquivo.insertText("\n" + self._texto_tab())
                self.setTextCursor(cursor_arquivo)
                self._criar_arquivos_embutidos()
                event.accept()
                return

        # Tab no cabeçalho leva para o conteúdo do arquivo, sem indentar o
        # cabeçalho nem alterar a numeração do documento principal.
        if (event.key() == Qt.Key_Tab
                and not event.modifiers()):
            cursor_arquivo = self.textCursor()
            nome_arquivo = nome_do_cabecalho(cursor_arquivo.block().text())
            if nome_arquivo is not None:
                proximo_bloco = cursor_arquivo.block().next()
                if proximo_bloco.isValid() and (
                        proximo_bloco.text().startswith((" ", "\t"))):
                    cursor_arquivo.setPosition(proximo_bloco.position())
                    self.setTextCursor(cursor_arquivo)
                else:
                    cursor_arquivo.movePosition(QTextCursor.EndOfLine)
                    cursor_arquivo.insertText("\n" + self._texto_tab())
                    self.setTextCursor(cursor_arquivo)
                self._criar_arquivos_embutidos()
                event.accept()
                return

        # Item-7a: Enter após linha de tópico (col-0) sem ':' → adiciona ':' antes da quebra
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers():
            cursor = self.textCursor()
            linha  = cursor.block().text()
            if (linha
                    and linha[0] not in (' ', '\t')
                    and not linha.rstrip().endswith(':')):
                cursor.movePosition(QTextCursor.EndOfLine)
                cursor.insertText(':')
                self.setTextCursor(cursor)
        # Item-7b: ':' no final de linha indentada → marca como sub-bloco (▸)
        if event.key() == Qt.Key_Colon:
            cursor2 = self.textCursor()
            linha2  = cursor2.block().text()
            # Só aplica em linhas indentadas (não col-0) que ainda não têm ▸
            if (linha2
                    and linha2[0] in (' ', '	')
                    and '▸' not in linha2
                    and cursor2.positionInBlock() == len(linha2)):
                # Encontra posição do primeiro char não-espaço
                stripped = linha2.lstrip()
                indent_len = len(linha2) - len(stripped)
                # Insere '▸ ' antes do conteúdo (após o recuo)
                cursor2.movePosition(QTextCursor.StartOfLine)
                cursor2.movePosition(QTextCursor.Right,
                    QTextCursor.MoveAnchor, indent_len)
                cursor2.insertText('▸ ')
                # Restaura cursor ao final da linha
                cursor2.movePosition(QTextCursor.EndOfLine)
                self.setTextCursor(cursor2)
        # Hard wrap automático no limite visual antes do menu flutuante.
        # O mesmo limite é desenhado como a única guia vertical do caderno.
        if (self._quebra_automatica_ativa
                and self._eh_hen()
                and len(event.text()) == 1
                and event.text().isprintable()
                and not (event.modifiers() & (Qt.ControlModifier | Qt.AltModifier))):
            cursor4 = self.textCursor()
            menu4 = getattr(self, '_float_menu', None)
            guia4 = (menu4.x() - 4) if menu4 is not None and menu4.isVisible() else 0
            cursor4_rect = self.cursorRect(cursor4)
            chegou_na_guia = guia4 > 0 and cursor4_rect.right() >= guia4
            if not cursor4.hasSelection() and chegou_na_guia:
                linha4     = cursor4.block().text()
                indent_len = len(linha4) - len(linha4.lstrip())
                cursor4.insertText('\n' + linha4[:indent_len])
                self.setTextCursor(cursor4)
        super().keyPressEvent(event)
        if recuo_para_nova_linha is not None:
            cursor_nova_linha = self.textCursor()
            if not cursor_nova_linha.hasSelection():
                cursor_nova_linha.insertText(recuo_para_nova_linha)
                self.setTextCursor(cursor_nova_linha)
        self._autocomplete.atualizar()

    def _limite_wrap_caderno(self) -> int:
        """Retorna a largura em pixels até a guia vertical antes do menu."""
        menu = getattr(self, '_float_menu', None)
        if menu is not None and menu.isVisible():
            return max(1, menu.x() - 4)
        return max(1, self.viewport().width())

    def _sincronizar_limite_wrap(self):
        """Mantém o wrap visual alinhado à guia, inclusive após fold/unfold."""
        if not getattr(self, '_wrap_caderno_ativo', False):
            return
        if self.lineWrapMode() == _modo_wrap("NoWrap"):
            return

        limite = self._limite_wrap_caderno()
        margem_documento = int(self.document().documentMargin())
        largura_texto = max(1, limite - margem_documento)
        modo_fixo = _modo_wrap("FixedPixelWidth")

        # Algumas versões do PySide6 não expõem FixedPixelWidth em
        # QPlainTextEdit. Nelas, o modo suportado mais próximo é WidgetWidth.
        if modo_fixo is None:
            modo_widget = _modo_wrap("WidgetWidth")
            if self.lineWrapMode() != modo_widget:
                self.setLineWrapMode(modo_widget)
            return

        if (self.lineWrapMode() != modo_fixo
                or self.lineWrapColumnOrWidth() != largura_texto):
            self.setLineWrapMode(modo_fixo)
            self.setLineWrapColumnOrWidth(largura_texto)

    def _criar_arquivos_embutidos(self):
        """Cria arquivos novos descritos no caderno, sem sobrescrever existentes."""
        caminho_caderno = getattr(self, "file_path", None)
        if not caminho_caderno:
            return

        for bloco in extrair_blocos(self.toPlainText()):
            try:
                destino = resolver_caminho_arquivo(bloco.nome, caminho_caderno)
                if os.path.exists(destino):
                    continue
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                with open(destino, "w", encoding="utf-8", newline="") as arquivo:
                    arquivo.write(bloco.conteudo)
            except Exception as erro:
                log.erro(
                    "EditorHen",
                    "_criar_arquivos_embutidos",
                    f"falha no bloco da linha {bloco.linha}",
                    str(erro),
                )

    # paintEvent removido: pautas desenhadas por _CodeLensOverlay.eventFilter
    # dentro da janela oficial de Paint do viewport (sem QPainter externo).
    # Ver _EDITOR_/Editor_Hen/_code_lens.py → _CodeLensOverlay._desenhar_pautas.

    # ══════════════════════════════════════════════════════════════════════
    # .hen — helpers e ações especiais
    # ══════════════════════════════════════════════════════════════════════

    def _eh_hen(self) -> bool:
        """True quando o arquivo aberto é .hen."""
        fp = getattr(self, 'file_path', None)
        return bool(fp and fp.lower().endswith('.hen'))

    def _inserir_data_hen(self):
        """Ctrl+Shift+T — insere a data de hoje como título # Dia, DD de Mês de AAAA."""
        import datetime
        _DIAS  = ['Segunda', 'Terça', 'Quarta', 'Quinta',
                  'Sexta', 'Sábado', 'Domingo']
        _MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
                  'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
        hoje   = datetime.date.today()
        titulo = (f"# {_DIAS[hoje.weekday()]}, {hoje.day} de "
                  f"{_MESES[hoje.month - 1]} de {hoje.year}\n")
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.StartOfLine)
        cursor.insertText(titulo)
        self.setTextCursor(cursor)

    def _toggle_modo_leitura_hen(self):
        """F4 — alterna modo leitura: sem gutter, margens laterais largas."""
        self._modo_leitura_hen = not getattr(self, '_modo_leitura_hen', False)
        leitura = self._modo_leitura_hen
        if leitura:
            if hasattr(self, 'area_numeros'): self.area_numeros.hide()
            if hasattr(self, 'regua_erros'):  self.regua_erros.hide()
            self.setViewportMargins(48, 10, 48, 10)
        else:
            if hasattr(self, 'area_numeros'): self.area_numeros.show()
            if hasattr(self, 'regua_erros'):  self.regua_erros.show()
            if hasattr(self, 'metricas'):     self.metricas.atualizar_margem()

    def _navegar_wikilink_hen(self, pos) -> bool:
        """Ctrl+Click sobre [[link]] — abre o arquivo referenciado.
        Retorna True se navegou (evento consumido), False se não havia link."""
        import re as _re_w, os as _os_w
        cursor  = self.cursorForPosition(pos)
        texto   = cursor.block().text()
        pos_col = cursor.positionInBlock()
        for m in _re_w.finditer(r'\[\[([^\]]+)\]\]', texto):
            if m.start() <= pos_col <= m.end():
                nome = m.group(1).strip()
                if not nome:
                    return False
                pasta = _os_w.path.dirname(getattr(self, 'file_path', '') or '') or '.'
                # Um wikilink sempre aponta para outro documento .hen.
                candidatos = (
                    (nome,) if nome.lower().endswith(".hen")
                    else (nome + ".hen",)
                )
                for cand in candidatos:
                    alvo = _os_w.path.join(pasta, cand)
                    if _os_w.path.isfile(alvo):
                        self._abrir_arquivo_hen(alvo)
                        return True
                # Arquivo não existe → cria novo .hen
                self._abrir_arquivo_hen(_os_w.path.join(pasta, nome + '.hen'))
                return True
        return False

    def _navegar_caminho_generico(self, pos) -> bool:
        """Ctrl+Click sobre uma URL (http/https) ou um caminho de arquivo/pasta
        em qualquer linguagem — abre no navegador ou na IDE/explorador do sistema.
        Retorna True se navegou (evento consumido), False se não havia nada."""
        import re as _re_g, os as _os_g
        cursor = self.cursorForPosition(pos)
        texto  = cursor.block().text()
        col    = cursor.positionInBlock()

        # URL http(s) — abre no navegador padrão
        for m in _re_g.finditer(r'https?://[^\s"\'<>\)\]]+', texto):
            if m.start() <= col <= m.end():
                from PySide6.QtGui  import QDesktopServices
                from PySide6.QtCore import QUrl
                QDesktopServices.openUrl(QUrl(m.group(0)))

                return True

        # Caminho de arquivo/pasta — Windows absoluto (C:\...), relativo
        # (./ ../ pasta/arquivo) ou qualquer trecho com barras.
        _RE_CAMINHO = (
            r'[A-Za-z]:[\\/][^\s"\'<>|?*]+'
            r'|\.{1,2}[\\/][^\s"\'<>|?*]+'
            r'|(?:[\w.\-]+[\\/])+[\w.\-]+'
        )
        for m in _re_g.finditer(_RE_CAMINHO, texto):
            if m.start() <= col <= m.end():
                bruto = m.group(0).strip('.,;:()[]')
                if not bruto:
                    continue

                pasta_base = _os_g.path.dirname(getattr(self, 'file_path', '') or '') or '.'
                candidatos = [bruto]
                if not _os_g.path.isabs(bruto):
                    candidatos.append(_os_g.path.join(pasta_base, bruto))
                    proj_path = getattr(self._autocomplete, '_project_path', None)
                    if proj_path:
                        candidatos.append(_os_g.path.join(proj_path, bruto))

                for alvo in candidatos:
                    alvo = _os_g.path.normpath(alvo)
                    if _os_g.path.isdir(alvo):
                        from PySide6.QtGui  import QDesktopServices
                        from PySide6.QtCore import QUrl
                        QDesktopServices.openUrl(QUrl.fromLocalFile(alvo))

                        return True
                    if (_os_g.path.isfile(alvo)
                            and _os_g.path.splitext(alvo)[1].lower() == ".hen"):
                        self._abrir_arquivo_hen(alvo)

                        return True

        return False

    def _abrir_arquivo_hen(self, caminho: str):
        """Solicita ao host que abra um arquivo relacionado."""
        if self._editor_host is None:
            return CapabilityUnavailable(
                "open_file", "O editor foi iniciado sem um host de aplicação."
            )
        return self._editor_host.open_file(caminho)

    def _avaliar_e_mostrar_quick_fix(self, linha: int, cursor) -> bool:
        """
        Núcleo compartilhado entre os dois gatilhos do quick-fix — mouse
        (_checar_tooltip_erro) e teclado (_checar_quick_fix_por_cursor /
        Ctrl+.). Calcula se `linha` oferece um quick-fix (import/instalar)
        e, se sim, mostra o PopupQuickFix ancorado nela. Retorna True
        quando mostrou algo, False quando a linha não tem quick-fix
        disponível (o chamador decide o que fazer nesse caso — mostrar
        tooltip simples, ignorar, etc.).
        """
        from PySide6.QtWidgets import QToolTip
        from LOG_.log import log as _log


        erros = {**self._erros_lint, **self._erros_imports}
        if linha not in erros:
            return False

        # Não mostra o quick-fix em cima de uma linha que o usuário ainda
        # está digitando — só porque "pr" (no meio de escrever "print(")
        # bate como nome indefinido pro lint não quer dizer que é um erro
        # de verdade; é só a palavra incompleta. Espera um tempo maior que
        # o debounce do lint (800 ms) depois da última tecla NESSA linha
        # antes de considerar o erro "assentado" o suficiente pra agir.
        LIMIAR_ASSENTAMENTO = 1.2
        if (linha == getattr(self, '_ultima_linha_editada', -1)
                and time.monotonic() - getattr(self, '_ultimo_edit_ts', 0.0) < LIMIAR_ASSENTAMENTO):
            return False

        msgs = getattr(self, '_mensagens_erros', {})
        tipo = erros[linha]
        # Bug A corrigido: fallback restaurado para sempre ter mensagem
        raw  = msgs.get(linha) or ("⚠  Aviso" if tipo == "warning" else "Erro")
        msg_traduzida = traduzir(raw, contexto="EDITORES/Lint")

        proj          = getattr(self, '_caminho_projeto', None)
        nome_modulo   = None
        pode_importar = False
        pode_instalar = False

        eh_import_invalido = linha in self._erros_imports

        if eh_import_invalido:
            # Linha É um import quebrado → extrai módulo diretamente do texto da linha
            # Bug C corrigido: não depende de _mensagens_erros (ValidadorImports não o popula)
            bloco = self.document().findBlockByNumber(linha - 1)
            texto_linha = bloco.text() if bloco.isValid() else ""
            nome_modulo = extrair_modulo_da_linha(texto_linha)
            if nome_modulo:
                msg_traduzida = f"Módulo '{nome_modulo}' não encontrado"
                if modulo_em_stdlib(nome_modulo) or modulo_em_venv(nome_modulo, proj):
                    # Módulo existe mas não foi importado (warning de nome)
                    pode_importar = True
                else:
                    # Módulo não instalado na .venv
                    pode_instalar = True
        else:
            # Erro de lint — tenta extrair nome indefinido do pyflakes
            nome_modulo = extrair_nome_undefined(raw)
            if nome_modulo:
                if modulo_em_stdlib(nome_modulo) or modulo_em_venv(nome_modulo, proj):
                    pode_importar = True
                else:
                    pode_instalar = True

        if not (nome_modulo and (pode_importar or pode_instalar)):
            return False

        pip_path   = achar_pip(proj)
        rect       = self.cursorRect(cursor)
        pos_global = self.viewport().mapToGlobal(rect.bottomLeft())
        pos_global.setY(pos_global.y() + 4)

        QToolTip.hideText()
        self._popup_quick_fix.mostrar(
            pos_global, msg_traduzida, nome_modulo,
            pode_importar, pode_instalar, pip_path, linha,
        )
        return True

    def _checar_tooltip_erro(self, pos):
        """
        Ao passar o mouse sobre linha com erro:
          • Se há quick-fix disponível (import / install) → exibe PopupQuickFix
          • Caso contrário → QToolTip simples em português (comportamento original)

        Uma vez aberto, o PopupQuickFix permanece visível enquanto o mouse
        se desloca até o botão Importar/Instalar — mesmo que o trajeto
        passe por linhas sem erro, ou com erro de outro tipo, no caminho.
        Ele só troca de conteúdo quando o cursor passa a estar sobre OUTRA
        linha que também ofereça um quick-fix (substituição legítima); fora
        isso, o fechamento é sempre por dismissal explícito — clique em
        outro lugar do editor (mousePressEvent) ou Esc (keyPressEvent) —
        nunca por causa do próprio movimento do mouse.
        """
        from PySide6.QtWidgets import QToolTip

        popup_aberto = self._popup_quick_fix.isVisible()

        # Mouse já está sobre a área do próprio popup (ex.: descendo da linha
        # de erro até o botão Instalar/Importar) → ignora completamente esta
        # chamada.
        if popup_aberto:
            pos_global = self.viewport().mapToGlobal(pos)
            if self._popup_quick_fix.geometry().contains(pos_global):
                return

        cursor = self.cursorForPosition(pos)
        linha  = cursor.blockNumber() + 1
        erros  = {**self._erros_lint, **self._erros_imports}

        if linha not in erros:
            # Linha sem erro no trajeto até o popup: NÃO fecha o quick-fix
            # que já estiver aberto — era essa reavaliação a cada pixel que
            # fazia o popup sumir antes do clique chegar ao botão.
            if not popup_aberto:
                QToolTip.hideText()
            return

        # Popup já visível para esta linha — não reposiciona
        if popup_aberto and self._popup_quick_fix.linha_atual() == linha:
            return

        if self._avaliar_e_mostrar_quick_fix(linha, cursor):
            return

        if not popup_aberto:
            # Sem quick-fix disponível → tooltip simples (comportamento
            # original). Só entra aqui quando NÃO havia popup de quick-fix
            # aberto — evita fechar um popup em uso por causa de uma linha
            # de erro diferente e não relacionada cruzada no trajeto até o
            # botão (mesmo raciocínio do bloco "linha not in erros" acima).
            msgs = getattr(self, '_mensagens_erros', {})
            tipo = erros[linha]
            raw  = msgs.get(linha) or ("⚠  Aviso" if tipo == "warning" else "Erro")
            self._popup_quick_fix.fechar()
            QToolTip.showText(
                self.viewport().mapToGlobal(pos),
                traduzir(raw, contexto="EDITORES/Tooltip"),
                self.viewport(),
            )

    def _checar_quick_fix_por_cursor(self):
        """
        Gatilho por TECLADO — equivalente ao _checar_tooltip_erro, mas
        ancorado no cursor de texto em vez do mouse. Disparado (com
        debounce de 450ms, ver _configurar) toda vez que o cursor de texto
        muda de posição; se ele fica parado numa linha com erro, mostra o
        mesmo PopupQuickFix — sem precisar do mouse. Mesma regra de nunca
        fechar por conta própria: só substitui o popup por outra linha que
        também tenha quick-fix; do contrário deixa o que já está aberto
        (por mouse ou teclado) em paz.
        """
        from PySide6.QtWidgets import QToolTip

        if not self.hasFocus():
            return  # cursor "mudou" por causa de outra aba/janela, não do usuário navegando aqui

        popup_aberto = self._popup_quick_fix.isVisible()
        cursor = self.textCursor()
        linha  = cursor.blockNumber() + 1
        erros  = {**self._erros_lint, **self._erros_imports}

        if linha not in erros:
            return

        if popup_aberto and self._popup_quick_fix.linha_atual() == linha:
            return

        if self._avaliar_e_mostrar_quick_fix(linha, cursor):
            return

        if not popup_aberto:
            msgs = getattr(self, '_mensagens_erros', {})
            tipo = erros[linha]
            raw  = msgs.get(linha) or ("⚠  Aviso" if tipo == "warning" else "Erro")
            rect = self.cursorRect(cursor)
            QToolTip.showText(
                self.viewport().mapToGlobal(rect.bottomLeft()),
                traduzir(raw, contexto="EDITORES/Tooltip"),
                self.viewport(),
            )

    def _abrir_quick_fix_no_cursor(self):
        """Ctrl+. — abre o quick-fix na linha do cursor imediatamente,
        sem esperar o debounce do gatilho por teclado. Atalho padrão de
        Quick Fix em IDEs (VS Code, IntelliJ etc.)."""
        self._timer_quick_fix_teclado.stop()
        self._checar_quick_fix_por_cursor()

    def _refresh_layout(self):
        """
        Força o Qt a reprocessar o layout visual do documento após operações
        de fold/unfold. Sem isso, blocos ocultados/revelados não reflectem
        imediatamente no viewport e a calha fica dessincronizada.
        """
        doc = self.document()
        if not doc:

            return

        bloco  = doc.firstBlock()
        inicio = bloco.position()
        fim    = doc.characterCount()
        doc.markContentsDirty(inicio, fim - inicio)
        # layout.update() é sinal Qt, não função — markContentsDirty já dispara o reprocessamento
        self.viewport().update()
        self.updateGeometry()
        self.update()
        QTimer.singleShot(0, self._sincronizar_limite_wrap)

    def focusOutEvent(self, event):
        """
        Cancela multi-cursor ao perder foco (Alt+Tab, clique em outro painel).
        Sem isso, o estado de multi-cursor fica sujo ao voltar para o editor.
        """
        if hasattr(self, "_multi_cursor"):
            self._multi_cursor.cancelar()
        super().focusOutEvent(event)

    def closeEvent(self, event):
        try:
            self.viewport().removeEventFilter(self._lens_overlay)
        except RuntimeError:
            pass
        super().closeEvent(event)

    # ⚠️  CodeEditor não é janela de topo — closeEvent() acima NUNCA dispara
    # quando a aba é fechada via TabWidget.removeTab() (só em janelas
    # flutuantes de topo). Por isso o TabWidget precisa chamar este método
    # explicitamente ANTES de removeTab(), ou as QThreads de fundo deste
    # editor (lint, diff gutter, busca do outline, autocomplete) continuam
    # rodando enquanto o editor é destruído — 'QThread: Destroyed while
    # thread is still running' no meio do uso normal, sem fechar a IDE.
    def encerrar_threads_bg(self):
        """Para todas as QThreads de fundo deste editor antes da aba fechar."""
        # _RunnableLint: QRunnable com autoDelete=True — sem quit()/wait().
        # Basta desconectar o sinal para que resultados em voo não cheguem
        # à UI depois que o editor é destruído.
        if self._signals_lint is not None:
            try:
                self._signals_lint.concluido.disconnect()
            except RuntimeError:
                pass
            self._signals_lint = None

        # _RunnableDiffGutter: mesmo padrão — desconecta sinais, sem quit()/terminate().
        if self._signals_diff_gutter is not None:
            try:
                self._signals_diff_gutter.diff_pronto.disconnect()
                self._signals_diff_gutter.hunks_prontos.disconnect()
            except RuntimeError:
                pass
            self._signals_diff_gutter = None

        outline = getattr(self, "_outline", None)
        if outline is not None:
            try:
                outline._cancelar_busca()
            except Exception:
                pass

        autocomplete = getattr(self, "_autocomplete", None)
        if autocomplete is not None and hasattr(autocomplete, "encerrar_threads"):
            try:
                autocomplete.encerrar_threads()
            except Exception:
                pass

    # ══════════════════════════════════════════════════════════════════
    # Resize / área de números / busca
    # ══════════════════════════════════════════════════════════════════

    def _atualizar_geometria_outline(self):
        """Editor_Hen — sem outline; só atualiza margens e float menu."""
        h_sticky = self._sticky.height() if hasattr(self, '_sticky') and self._sticky.isVisible() else 0
        if hasattr(self, '_barra_status'):
            self._barra_status.posicionar()
        altura_status = self._barra_status.ALTURA if hasattr(self, '_barra_status') else 0
        self.setViewportMargins(
            self.metricas.largura_area_numeros(), h_sticky,
            ReguaErros.LARGURA, altura_status
        )
        if hasattr(self, '_float_menu'):
            self._float_menu.posicionar()
        if getattr(self, '_painel_busca', None) and self._painel_busca.isVisible():
            self._painel_busca._reposicionar()
        if hasattr(self, '_pauta_gutter_overlay'):
            self._pauta_gutter_overlay.sync_geometry()

    def toggle_outline(self):
        """Editor_Hen — sem outline."""
        pass

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, '_barra_status'):
            self._barra_status.posicionar()
        if getattr(self, '_diff_inline', None) is not None:
            self._diff_inline.reposicionar()
        larg_calha = self.metricas.largura_area_numeros()
        self.area_numeros.setGeometry(0, 0, larg_calha, self.height())
        if hasattr(self, '_regua_erros'):
            x = self.width() - ReguaErros.LARGURA
            self._regua_erros.setGeometry(x, 0, ReguaErros.LARGURA, self.height())
        self._atualizar_geometria_outline()
        if hasattr(self, '_regua_erros'):
            self._regua_erros.raise_()
        if hasattr(self, '_barra_salto'):
            self._barra_salto.posicionar()
        pass  # _scrollbar_fold removido
        if hasattr(self, '_float_menu'):
            self._float_menu.posicionar()

    def showEvent(self, event):
        super().showEvent(event)

    @Slot(QRect, int)
    def _atualizar_area_numeros(self, rect: QRect, dy: int):
        if dy:
            self.area_numeros.scroll(0, dy)
        else:
            self.area_numeros.update(0, rect.y(), self.area_numeros.width(), rect.height())
        if getattr(self, '_diff_inline', None) is not None:
            self._diff_inline.reposicionar()
        self._sincronizar_limite_wrap()

    def _abrir_busca(self): self.abrir_busca()
    def abrir_substituicao(self):
        if getattr(self, '_painel_busca', None):
            self._painel_busca.abrir_substituicao()

    def _abrir_substituicao(self): self.abrir_substituicao()
    def set_projeto(self, caminho: str):
        self._caminho_projeto = caminho
        self._autocomplete.set_project_path(caminho)

    # ══════════════════════════════════════════════════════════════════
    # Navegação
    # ══════════════════════════════════════════════════════════════════

    def centralizar_linha_cursor(self):
        """Ctrl+Space — centraliza no viewport a linha onde está o cursor,
        sem mover o cursor nem alterar a seleção."""
        self.centerCursor()

    # ⚠️  função grande (56 linhas)
    def ir_para_linha(self, numero_linha: int):
        """
        Navega para a linha indicada (1-based).

        Comportamento:
          - Linha já visível  → só move o cursor, NÃO altera o scroll.
          - Linha fora da tela → move o cursor E centraliza no viewport.

        IMPORTANTE: verticalScrollBar usa unidades de LINHAS, não pixels.

        ⚠️  ZONA CRÍTICA — NÃO ALTERE A LÓGICA SEM LER:
        ─────────────────────────────────────────────────
        setTextCursor() chama ensureCursorVisible() internamente, que pode
        mover o scroll mesmo quando a linha já está visível. A solução:
          1. Calcula ja_vis ANTES de chamar setTextCursor.
          2. Se já visível: salva o valor do scrollbar e restaura via
             QTimer.singleShot(0) — cancelando o scroll indevido.
          3. Se fora da tela: centraliza via QTimer.singleShot(0).
        O QTimer.singleShot(0) garante que a restauração/centralização
        ocorre APÓS o ensureCursorVisible do Qt processar.
        NÃO use QTimer de delay maior (ex: 10ms) — causa flash visível.
        NÃO use ensureCursorVisible() diretamente — piora o problema.
        """
        bloco = self.document().findBlockByNumber(numero_linha - 1)
        if not bloco.isValid():

            return

        linha_0  = numero_linha - 1
        h_linha  = max(1, self.fontMetrics().height())
        h_sticky = (self._sticky.height()
                    if hasattr(self, '_sticky') and self._sticky.isVisible()
                    else 0)
        h_vp     = max(h_linha, self.viewport().height() - h_sticky)
        n_vis    = max(1, h_vp // h_linha)
        primeiro = self.firstVisibleBlock().blockNumber()
        ultimo   = primeiro + n_vis - 1
        ja_vis   = primeiro <= linha_0 <= ultimo

        sb  = self.verticalScrollBar()
        val = sb.value()

        cursor = QTextCursor(bloco)
        self.setTextCursor(cursor)
        self.setFocus()

        if ja_vis:
            # Linha já visível: cancela qualquer scroll que ensureCursorVisible
            # possa ter feito e mantém a posição original.
            QTimer.singleShot(0, lambda: sb.setValue(val))
        else:
            # Linha fora da tela: centraliza no viewport.
            def _revelar():
                alvo = max(0, linha_0 - n_vis // 2)
                sb.setValue(alvo)
            QTimer.singleShot(0, _revelar)

    # ══════════════════════════════════════════════════════════════════
    # Arquivo
    # ══════════════════════════════════════════════════════════════════

    def set_file_path(self, caminho: str):
        if not caminho or os.path.splitext(caminho)[1].lower() != ".hen":
            return False
        caminho = os.path.abspath(caminho)
        self.file_path     = caminho
        self.original_text = self.toPlainText()
        self.estado.definir_caminho(caminho)
        self.estado.definir_texto_original(self.original_text)
        return True

    def is_modified(self) -> bool:
        return self.toPlainText() != self.original_text

    # ⚠️  função grande (59 linhas)
    def load_file(self, caminho: str) -> bool:
        if not caminho or os.path.splitext(caminho)[1].lower() != '.hen':
            QMessageBox.warning(
                self,
                "Arquivo não suportado",
                "O Editor_Hen aceita exclusivamente arquivos com extensão .hen.",
            )
            return False
        caminho = os.path.abspath(caminho)
        try:
            conteudo, enc = _ler_arquivo(caminho)

            if conteudo == self.toPlainText():
                self._encoding = enc
                if self.file_path != caminho:
                    self.set_file_path(caminho)
                if hasattr(self, '_barra_status'):
                    self._barra_status.atualizar_arquivo(caminho)
                return True

            # Salva estado do arquivo anterior antes de trocar o conteúdo
            self._salvar_estado_arquivo()

            cursor_atual = self.textCursor()
            linha  = cursor_atual.blockNumber()
            coluna = cursor_atual.positionInBlock()

            # Desabilita undo/redo durante reload — reload do disco nao e desfeito pelo usuario
            self.document().setUndoRedoEnabled(False)
            try:
                doc_cursor = QTextCursor(self.document())
                doc_cursor.beginEditBlock()
                doc_cursor.select(QTextCursor.Document)
                doc_cursor.removeSelectedText()
                doc_cursor.insertText(conteudo)
                doc_cursor.endEditBlock()
            finally:
                self.document().setUndoRedoEnabled(True)

            novo_bloco = self.document().findBlockByNumber(linha)
            if novo_bloco.isValid():
                pos_alvo = novo_bloco.position() + min(coluna, max(0, novo_bloco.length() - 1))
            else:
                pos_alvo = 0
            novo_cursor = QTextCursor(self.document())
            novo_cursor.setPosition(pos_alvo)
            self.setTextCursor(novo_cursor)

            self._encoding = enc
            self.set_file_path(caminho)
            self._trocar_realce_por_extensao(caminho)  # troca para JSON se necessário
            if hasattr(self, '_barra_status'):
                self._barra_status.atualizar_arquivo(caminho)
            QTimer.singleShot(500, self._atualizar_sticky_scroll)
            QTimer.singleShot(600, self._atualizar_code_lens)
            if hasattr(self, '_validador_imports'):
                QTimer.singleShot(900, self._validador_imports.verificar_agora)
            # Restaura estado persistido (BPs, bookmarks, folds) para o novo arquivo
            QTimer.singleShot(50, self._restaurar_estado_arquivo)
            # IMP-01: diff git na calha
            # O diff não é disparado automaticamente ao trocar de arquivo.

            return True

        except Exception as e:
            QMessageBox.critical(None, "Erro ao abrir", str(e))

            return False

    def _iniciar_diff_gutter(self, caminho: str = None):
        """Atualiza o gutter Git somente quando uma ação explícita solicitar."""
        import os
        from LOG_.log import log as _log
        # Hunks antigos ficam inválidos depois de salvar — fecha o diff
        # embutido pra não mostrar conteúdo desatualizado.
        if getattr(self, '_diff_inline', None) is not None:
            self._diff_inline.fechar()
        arq  = caminho or getattr(self, "file_path", None)
        if not arq:
            self.area_numeros.set_git_changes({})

            return

        proj = getattr(self, "_caminho_projeto", None) or os.path.dirname(arq)
        try:
            git_disponivel = bool(self._editor_host.git_available)
        except Exception:
            git_disponivel = False
        if not git_disponivel:
            self.area_numeros.set_git_changes({})
            self.area_numeros.set_git_hunks([])
            return
        _log.info("Editor.py", "_iniciar_diff_gutter", f"arquivo={arq!r}  proj={proj!r}")
        try:
            from .Ui.diff_git_gutter import _RunnableDiffGutter
        except Exception as e:
            _log.erro("Editor.py", "_iniciar_diff_gutter", "import _RunnableDiffGutter falhou", str(e))

            return

        from PySide6.QtCore import QThreadPool

        # Desconecta sinais do runnable anterior — resultados em voo não
        # devem chegar à UI depois que um novo diff já foi iniciado.
        if self._signals_diff_gutter is not None:
            try:
                self._signals_diff_gutter.diff_pronto.disconnect()
                self._signals_diff_gutter.hunks_prontos.disconnect()
            except RuntimeError:
                pass
            self._signals_diff_gutter = None

        r = _RunnableDiffGutter(arq, proj, editor_host=self._editor_host)
        self._signals_diff_gutter = r.signals
        r.signals.diff_pronto.connect(self.area_numeros.set_git_changes)
        r.signals.hunks_prontos.connect(self.area_numeros.set_git_hunks)
        QThreadPool.globalInstance().start(r)

    def _set_git_hunk_realce(self, linhas: list[int]):
        """Realça levemente as linhas do hunk git ao hover na barra da calha.
        Usa UserProperty+101 como marker para não conflitar com lint (+100).
        linhas vazia → remove o realce.
        """
        from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextFormat, QColor, QBrush
        _MARKER = QTextFormat.UserProperty + 101
        _preservar = [
            s for s in self.extraSelections()
            if not s.format.property(_MARKER)
        ]
        if not linhas:
            self.setExtraSelections(_preservar)

            return

        area  = self.area_numeros
        _CORES = {
            "added":    area.cor_git_added,
            "modified": area.cor_git_modified,
            "deleted":  area.cor_git_deleted,
        }
        novas = []
        for l1 in linhas:
            bloco = self.document().findBlockByNumber(l1 - 1)
            if not bloco.isValid():
                continue
            tipo     = area._git.get(l1, "added")
            cor_base = QColor(_CORES.get(tipo, area.cor_git_added))
            cor_base.setAlpha(35)
            fmt = QTextCharFormat()
            fmt.setBackground(QBrush(cor_base))
            fmt.setProperty(_MARKER, True)
            sel          = QTextEdit.ExtraSelection()
            sel.format   = fmt
            sel.cursor   = QTextCursor(bloco)
            sel.cursor.select(QTextCursor.LineUnderCursor)
            novas.append(sel)
        self.setExtraSelections(_preservar + novas)

    def ir_para_proxima_mudanca_git(self):
        """Navega para a próxima linha modificada no diff git.
        Cicla: ao chegar no fim volta para a primeira alteração.
        """
        git = getattr(self.area_numeros, '_git', {})
        if not git:
            log.info("Editor/__init__.py", "ir_para_proxima_mudanca_git",
                     "nenhuma mudança git para navegar")
            return
        linhas     = sorted(git.keys())
        linha_atual = self.textCursor().blockNumber() + 1
        # Próxima linha modificada após o cursor atual
        for l in linhas:
            if l > linha_atual:
                self.ir_para_linha(l)
                return
        # Wrap-around: volta à primeira mudança
        self.ir_para_linha(linhas[0])

    def save_file(self, caminho: str = None) -> bool:
        if caminho is None:
            caminho = self.file_path
        if caminho is None:
            # IMP-11: prioriza a raiz do projeto aberto; sem projeto, cai na
            # última pasta usada para salvar no editor (QSettings por contexto)
            from PySide6.QtCore import QSettings
            _settings = QSettings("hen", "hen_IDE")
            _dir_inicial = (
                (self._editor_host.project_path or "")
                if self._editor_host is not None
                else ""
            ) or _settings.value("ultima_pasta_salvar_editor", "")
            caminho, _ = QFileDialog.getSaveFileName(
                self, "Salvar Como", _dir_inicial,
                "Arquivos HEN (*.hen)"
            )
            if not caminho:

                return False

            _settings.setValue("ultima_pasta_salvar_editor", os.path.dirname(caminho))

        caminho = os.path.abspath(caminho)
        if not os.path.splitext(caminho)[1]:
            caminho += ".hen"
        if os.path.splitext(caminho)[1].lower() != ".hen":
            QMessageBox.warning(
                self,
                "Extensão não permitida",
                "O hen salva exclusivamente arquivos com extensão .hen.",
            )
            return False

        # Captura conteudo na UI thread — toPlainText() nao e thread-safe
        conteudo = self.toPlainText()
        blocos_embutidos = (
            extrair_blocos(conteudo)
            if caminho.lower().endswith(".hen")
            else []
        )
        self._salvando_internamente = True
        self._encoding = 'utf-8'
        self.set_file_path(caminho)      # atualiza original_text imediatamente
        self.arquivo_salvo.emit(caminho)  # notifica UI (status bar, reindex) sem esperar disco
        self._salvar_estado_arquivo()     # persiste BPs/bookmarks/folds

        # Escrita em daemon thread — nao bloqueia a UI thread
        def _gravar():
            try:
                with open(caminho, "w", encoding='utf-8') as f:
                    f.write(conteudo)
                self._gravar_arquivos_embutidos(caminho, blocos_embutidos)
            except Exception as e:
                from LOG_.log import log
                log.erro("Editor.py", "save_file._gravar", "falha na escrita", str(e))

        t = threading.Thread(target=_gravar, daemon=True)
        t.start()
        # Mantem flag True ate watcher processar o evento de mudanca do arquivo
        QTimer.singleShot(500, lambda: setattr(self, '_salvando_internamente', False))

        return True

    def _gravar_arquivos_embutidos(
            self,
            caminho_caderno: str,
            blocos: list,
    ):
        """Atualiza os arquivos descritos no caderno após salvar o .hen."""
        destinos: dict[str, str] = {}
        for bloco in blocos:
            try:
                destino = resolver_caminho_arquivo(bloco.nome, caminho_caderno)
                destinos[destino] = bloco.conteudo
            except Exception as erro:
                log.erro(
                    "EditorHen",
                    "_gravar_arquivos_embutidos",
                    f"bloco inválido na linha {bloco.linha}",
                    str(erro),
                )

        for destino, conteudo in destinos.items():
            try:
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                with open(destino, "w", encoding="utf-8", newline="") as arquivo:
                    arquivo.write(conteudo)
            except Exception as erro:
                log.erro(
                    "EditorHen",
                    "_gravar_arquivos_embutidos",
                    f"falha ao gravar {destino!r}",
                    str(erro),
                )

    # ⚠️  except genérico vazio
    def _atualizar_code_lens(self):
        """Atualiza usages do CodeLens reusando o indexador da main_window."""
        caminho = getattr(self, "file_path", None)
        if not caminho:

            return

        try:
            idx = (
                self._editor_host.get_indexer()
                if self._editor_host is not None else None
            )
            if idx is None or isinstance(idx, CapabilityUnavailable):

                return

            usages = idx.consultas.usages_por_arquivo(caminho)
            self.area_numeros.atualizar_usages(usages)
        except Exception:
            pass

    def _atualizar_sticky_scroll(self):
        if hasattr(self, '_sticky'):
            self._sticky._atualizar()

    def _ao_erros_imports(self, erros: dict):
        self._erros_imports = erros
        self._atualizar_gutter_erros()

    def _atualizar_gutter_erros(self):
        merged = {**self._erros_lint, **self._erros_imports}

        log.info(
            "Editor.py",
            "_atualizar_gutter_erros",
            f"gutter atualizado: total={len(merged)} "
            f"lint={len(self._erros_lint)} imports={len(self._erros_imports)}"
        )
        self.area_numeros.set_erros(merged)
        if hasattr(self, '_regua_erros'):
            self._regua_erros.set_erros(merged)
        if hasattr(self, '_barra_status'):
            self.erros_atualizados.emit(len(merged))

    # ══════════════════════════════════════════════════════════════════
    # Persistência de estado (BPs, bookmarks, folds)
    # ══════════════════════════════════════════════════════════════════

    def _salvar_estado_arquivo(self) -> None:
        """Captura BPs, bookmarks e folds do estado atual e persiste em disco."""
        try:
            if not getattr(self, 'file_path', None):

                return

            cur = self.textCursor()
            self.estado.definir_posicao(
                cur.blockNumber() + 1,
                cur.positionInBlock(),
                self.verticalScrollBar().value(),
            )
            self.estado.definir_breakpoints(self.area_numeros.get_breakpoints())
            self.estado.definir_bookmarks(self.area_numeros.get_bookmarks())
            _folds_salvar = {r.start_block.blockNumber() for r in self._fold_regions if r.collapsed}
            self.estado.definir_folds(_folds_salvar)
            self.estado.salvar()
        except Exception as e:
            log.aviso("Editor.py", "_salvar_estado_arquivo", "falha", str(e))

    def _restaurar_estado_arquivo(self) -> None:
        """Restaura BPs, bookmarks e folds do disco para a UI após load_file."""
        try:
            if not self.estado.carregar():

                return  # nenhum estado salvo — começa limpo

            # Breakpoints
            self.area_numeros.set_breakpoints(self.estado.obter_breakpoints())
            if hasattr(self, '_regua_erros'):
                self._regua_erros.set_breakpoints(self.estado.obter_breakpoints())
            # Bookmarks
            self.area_numeros.set_bookmarks(self.estado.obter_bookmarks())
            # Folds — recria FoldRegions via recolher_bloco (usa QTextBlock real)
            self._fold_regions = []
            for bloco_num in self.estado.obter_folds():
                bloco = self.document().findBlockByNumber(bloco_num)
                if bloco.isValid():
                    self.recolher_bloco(bloco)
            self.area_numeros.update()
            # Cursor e scroll — restaura posição onde o usuário parou
            linha, col, scroll_y = self.estado.obter_posicao()
            bloco_alvo = self.document().findBlockByNumber(max(0, linha - 1))
            if bloco_alvo.isValid():
                pos = bloco_alvo.position() + min(col, max(0, bloco_alvo.length() - 1))
                cur = QTextCursor(self.document())
                cur.setPosition(pos)
                self.setTextCursor(cur)
            self.verticalScrollBar().setValue(scroll_y)
        except Exception as e:
            log.aviso("Editor.py", "_restaurar_estado_arquivo", "falha", str(e))

    # ⚠️  função grande (69 linhas)
    def contextMenuEvent(self, event):

        cur     = self.textCursor()
        tem_sel = cur.hasSelection()
        doc     = self.document()

        itens = [
            # ── Histórico ────────────────────────────────────────────
            ("Desfazer",              "mdi.undo",                    self.undo),
            ("Refazer",               "mdi.redo",                    self.redo),
            None,
            # ── Área de transferência ────────────────────────────────
            ("Recortar",              "mdi.content-cut",             self.cut),
            ("Copiar",                "mdi.content-copy",            self.copy),
            ("Colar",                 "mdi.content-paste",           self.paste),
            ("Deletar",               "mdi.delete-outline",          cur.removeSelectedText),
            None,
            ("Selecionar Tudo",       "mdi.select-all",              self.selectAll),
            None,
            # ── Manipulação de linhas ────────────────────────────────
            ("Comentar / Descomentar","mdi.comment-outline",         self.comentar_linha),
            ("Duplicar Linha",        "mdi.content-duplicate",       self.duplicar_linha),
            ("Deletar Linha",         "mdi.minus-box-outline",       self.deletar_linha),
            ("Mover Linha Acima",     "mdi.arrow-up-bold-outline",   self.mover_linha_cima),
            ("Mover Linha Abaixo",    "mdi.arrow-down-bold-outline", self.mover_linha_baixo),
            None,
            # ── Busca ────────────────────────────────────────────────
            ("Buscar",                "mdi.magnify",                 self.abrir_busca),
            ("Buscar e Substituir",   "mdi.find-replace",            self.abrir_substituicao),
            None,
            # ── Navegação ────────────────────────────────────────────
            ("Ir para Definição",     "mdi.arrow-right-circle-outline", self._ir_definicao.ir_para_definicao),
            ("Voltar Definição",      "mdi.arrow-left-circle-outline",  self._ir_definicao.voltar),
            None,
            # ── Dobramento ───────────────────────────────────────────
            ("Recolher Bloco",        "mdi.chevron-up",              self.recolher_bloco),
            ("Expandir Bloco",        "mdi.chevron-down",            self.expandir_bloco),
            None,

        ]

        # Removido a pedido do usuário: item "Instalar '{modulo}' via pip" no menu
        # de contexto (botão direito). Ficava sobreposto ao editor e travava a
        # seleção/cópia de texto na linha. A instalação via pip agora só acontece
        # pelo popup de hover (PopupQuickFix), que já cobre o mesmo caso de uso.
        cursor_pos   = self.cursorForPosition(event.pos())
        linha_num    = cursor_pos.block().blockNumber() + 1

        # IMP-04: "Adicionar import X" — aparece quando pyflakes detecta nome
        # indefinido E o modulo e importavel (stdlib ou instalado na venv da IDE).
        # Busca em ±3 linhas ao redor do clique: tolera clicar em linha vazia
        # proxima ao erro, o que e comum quando o tooltip aparece abaixo do codigo.
        import re as _re
        _msgs_err = getattr(self, '_mensagens_erros', {})
        _erros_l  = getattr(self, '_erros_lint', {})
        _nome_imp = None
        for _delta in range(4):           # testa 0, 1, 2, 3
            for _ln in ([linha_num] if _delta == 0
                        else [linha_num - _delta, linha_num + _delta]):
                _msg_raw = _msgs_err.get(_ln, "")
                _m_u = _re.search(r"'(\w+)' is not defined", _msg_raw)
                if _m_u and _erros_l.get(_ln) == "error":
                    _nome_imp = _m_u.group(1)
                    break
            if _nome_imp:
                break
        if _nome_imp and self._modulo_existe(_nome_imp):
            itens.append(None)
            itens.append((
                f"Adicionar 'import {_nome_imp}'",
                "mdi.import",
                lambda n=_nome_imp: self._inserir_import_modulo(n),
            ))

        menu = henContextMenu(parent=self, itens=itens)

        # habilita/desabilita conforme estado
        menu.acao("Desfazer").setEnabled(doc.isUndoAvailable())
        menu.acao("Refazer").setEnabled(doc.isRedoAvailable())
        menu.acao("Recortar").setEnabled(tem_sel)
        menu.acao("Copiar").setEnabled(tem_sel)
        menu.acao("Deletar").setEnabled(tem_sel)

        menu.exec(event.globalPos())

    def _executar_via_mainwindow(self):
        """Solicita a execução do arquivo através do contrato do host."""
        if self._editor_host is None:
            return CapabilityUnavailable(
                "run_file", "O editor foi iniciado sem um host de aplicação."
            )
        caminho = getattr(self, "file_path", None)
        return (
            self._editor_host.run_file(caminho)
            if caminho else self._editor_host.run_current_file()
        )

    def _abrir_debugger_via_mainwindow(self):
        """Solicita depuração através do contrato do host."""
        if self._editor_host is None:
            return CapabilityUnavailable(
                "debug_file", "O editor foi iniciado sem um host de aplicação."
            )
        caminho = getattr(self, "file_path", None)
        return (
            self._editor_host.debug_file(caminho)
            if caminho else self._editor_host.start_debug()
        )

    @staticmethod
    def _modulo_existe(nome: str) -> bool:
        import importlib.util
        try:

            return importlib.util.find_spec(nome) is not None

        except (ModuleNotFoundError, ValueError):

            return False

    def _inserir_import_modulo(self, modulo: str):
        """IMP-04: insere 'import <modulo>' apos os imports existentes no arquivo."""
        import re
        from PySide6.QtGui import QTextCursor
        doc    = self.document()
        linhas = doc.toPlainText().split("\n")

        # Nao duplicar se ja existe
        for l in linhas:
            if re.match(rf"^\s*import\s+{re.escape(modulo)}\b", l) or \
               re.match(rf"^\s*from\s+{re.escape(modulo)}\s+import", l):
                log.info("Editor.py", "_inserir_import_modulo",
                         f"import {modulo} ja existe — nada a fazer")
                return

        # Encontra ultima linha de import para inserir logo apos
        ultima_import = 0
        for i, l in enumerate(linhas):
            if re.match(r"^\s*(import\s|from\s+\w)", l):
                ultima_import = i + 1

        cursor = QTextCursor(doc)
        if ultima_import > 0:
            bloco = doc.findBlockByNumber(ultima_import)
            cursor.setPosition(bloco.position())
        else:
            cursor.movePosition(QTextCursor.Start)

        cursor.insertText(f"import {modulo}\n")
        log.ok("Editor.py", "_inserir_import_modulo", f"import {modulo} inserido")


# Alias de compatibilidade — mixin_projeto.py importa EditorHen
EditorHen = CodeEditor
