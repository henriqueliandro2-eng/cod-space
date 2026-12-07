# 📁 _MOTORES_/_VENV_HEN_/painel.py
"""
PainelVenvhen — painel de criação e gerenciamento do ambiente virtual
isolado da hen IDE, usado pelas bibliotecas internas (mic/TTS/Ren).

Caminho do ambiente:
    PASTA_APPDATA/_venv_hen_/ (separado entre sandbox e executável)

Estados visuais:
    "sem_venv"  → botão de criação + descrição
    "criando"   → barra de progresso + log em tempo real
    "pronto"    → status, versão Python, pacotes instalados, botões rápidos

Criação em 3 etapas via QProcess (sem bloquear a UI):
    1. python -m venv <appdata.venv_compartilhada>
    2. pip install --upgrade pip setuptools wheel
    3. (opcional) instalar libs extras solicitadas pelo usuário
"""

from __future__ import annotations
import os
import shutil
import subprocess
import sys
from PySide6.QtCore import QProcess, QThread, Qt, QSize, Signal
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from LOG_.log import log
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from _NUCLEO_.contratos import CapabilityUnavailable
_ARQ = "painel_venv_hen.py"

# Pacotes sugeridos (nome_exibição, nome_pip, descrição)
# Regra: só entram aqui pacotes que SAÍRAM do executável principal e têm
# implementação ativa na IDE. Versões pinadas = versões testadas e confirmadas.
# Ao adicionar novo pacote: confirmar versão no ambiente de dev antes de pinar.
_PACOTES_SUGERIDOS: list[tuple[str, str, str]] = [
    # ── Áudio — microfone do painel IAS ───────────────────────────────────────
    ("sounddevice 0.5.5",  "sounddevice==0.5.5",
     "Captura de áudio via PortAudio.\nNecessário para gravar voz no painel IA.\n"
     "Versão testada: 0.5.5"),
    ("numpy 2.4.6",        "numpy==2.4.6",
     "Computação numérica. Dependência direta do sounddevice.\n~25 MB.\n"
     "Versão testada: 2.4.6"),

    # ── Imagem — Images Explorer ───────────────────────────────────────────────
    ("Pillow 12.2.0",      "pillow==12.2.0",
     "Processamento de imagens (PIL).\nUsado pelo Images Explorer (converter, redimensionar,\n"
     "girar, espelhar, recortar, escala de cinza, QR).\n~15 MB.\nVersão testada: 12.2.0"),
    # ── IA — memória vetorial semântica ───────────────────────────────────────────
    ("sentence-transformers", "sentence-transformers",
     "Embeddings de texto para busca semântica.\nAtiva o índice de memória vetorial da IA hen —\n"
     "permite encontrar contexto por similaridade de significado.\n~500 MB."),
    ("faiss-cpu",          "faiss-cpu",
     "Índice vetorial de alta performance (FAISS — Meta AI).\nAcelera a busca semântica em projetos grandes.\n"
     "Dependência do módulo de memória vetorial da IA.\n~50 MB."),
]

# ── Thread de busca de Pythons no sistema ─────────────────────────────────────

class _BuscadorPython(_ThreadSegura):
    """Varre PATH e locais comuns, emite (exe, versao) para cada Python encontrado."""
    encontrado = Signal(str, str)
    concluido  = Signal()

    _LOCAIS_WIN = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python"),
        os.path.expandvars(r"%APPDATA%\Python"),
        r"C:\Python",
        r"C:\Program Files\Python",
        r"C:\Program Files (x86)\Python",
    ]

    # ⚠️  função grande (54 linhas) | except genérico vazio
    def run(self):
        vistos: set[str] = set()

        def _emitir(exe: str):
            exe = os.path.normcase(os.path.abspath(exe))
            if exe in vistos or not os.path.isfile(exe):

                return

            vistos.add(exe)
            versao = self._versao(exe)
            if versao:
                self.encontrado.emit(exe, versao)

        for nome in ("python", "python3", "python3.13", "python3.12",
                     "python3.11", "python3.10", "python3.9"):
            found = shutil.which(nome)
            if found:
                _emitir(found)

        if sys.platform == "win32":
            try:
                py = shutil.which("py")
                if py:
                    out = subprocess.check_output(
                        [py, "--list-paths"],
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                        **opcoes_processo_sem_console(capturar_saida=True),
                    ).decode(errors="ignore")
                    for linha in out.splitlines():
                        for parte in linha.strip().split():
                            if parte.lower().endswith("python.exe"):
                                _emitir(parte)
            except Exception:
                pass

            for raiz in self._LOCAIS_WIN:
                if not os.path.isdir(raiz):
                    continue
                for entrada in os.scandir(raiz):
                    if not entrada.is_dir():
                        continue
                    for sub in ("Scripts", ""):
                        _emitir(os.path.join(entrada.path, sub, "python.exe"))
        else:
            for prefixo in ("/usr", "/usr/local",
                            os.path.expanduser("~/.local"),
                            "/opt/homebrew", "/opt/local"):
                for nome in ("python3", "python"):
                    _emitir(os.path.join(prefixo, "bin", nome))

        self.concluido.emit()

    @staticmethod
    def _versao(exe: str) -> str:
        # BUG-202807-09b / BUG-202807-14c: check_output(stderr=STDOUT) cria
        # _readerthread sem COM -> 0x8001010d. Fix: stdout=PIPE + stderr=DEVNULL
        # -> communicate() faz leitura bloqueante direta, sem reader thread.
        try:
            result = subprocess.run(
                [exe, "--version"],
                timeout=3,
                **opcoes_processo_sem_console(
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                ),
            )
            out = result.stdout.decode(errors="ignore").strip()
            return out.split()[-1] if out.startswith("Python") else ""

        except Exception:
            return ""

class PainelVenvhen(QWidget):
    """Painel de gerenciamento do _venv_hen_ da hen IDE."""

    venv_criada = Signal()   # emitido quando a criação terminar com sucesso

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self._host = host
        self._processo:    QProcess | None = None   # criação da venv
        self._processo_op: QProcess | None = None   # install/uninstall do usuário
        self._etapa    = 0         # 0=venv, 1=pip base, 2=lib extra
        self._lib_extra = ""       # pip name da lib sendo instalada
        self._nome_op   = ""       # nome do pacote em operação do usuário
        self._python_selecionado: str = sys.executable  # padrão: Python que iniciou a IDE
        self._buscador: _BuscadorPython | None = None
        self._construir_ui()
        self._mostrar_estado()

    def _venv_pasta(self) -> str:
        resultado = self._host.venv_path()
        if isinstance(resultado, CapabilityUnavailable):
            raise RuntimeError(resultado.message)
        return resultado

    def _python_venv(self) -> str:
        resultado = self._host.python_executable()
        if isinstance(resultado, CapabilityUnavailable):
            raise RuntimeError(resultado.message)
        return resultado

    def _venv_existe(self) -> bool:
        resultado = self._host.venv_exists()
        if isinstance(resultado, CapabilityUnavailable):
            raise RuntimeError(resultado.message)
        return resultado

    # ── Construção da UI ─────────────────────────────────────────────────

    # ⚠️  função grande (51 linhas)
    def _construir_ui(self):
        tema = self._host.get_theme()
        if isinstance(tema, CapabilityUnavailable):
            tema = {}
        fundo = tema.get("interface.fundo", "#070706")
        painel = tema.get("interface.fundo_painel", "#0d0d0d")
        texto = tema.get("interface.texto", "#e0e0e0")
        verde  = "#4ec994"

        self.setStyleSheet(f"background: {fundo}; color: {texto};")

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        # ── Cabeçalho fixo ───────────────────────────────────────────────
        self._cab = QWidget()
        self._cab.setFixedHeight(36)
        self._cab.setStyleSheet(f"background: {painel};")
        lay_cab = QHBoxLayout(self._cab)
        lay_cab.setContentsMargins(10, 0, 8, 0)
        lay_cab.setSpacing(8)

        ico = QLabel()
        ico.setPixmap(icone_tema("mdi.snake").pixmap(18, 18))
        lay_cab.addWidget(ico)

        lbl_titulo = QLabel("_venv_hen_")
        lbl_titulo.setStyleSheet(
            f"color: {verde}; font-weight: bold; font-size: 12px; font-family: monospace;"
        )
        lay_cab.addWidget(lbl_titulo)
        lay_cab.addStretch()

        self._lbl_status_cab = QLabel("verificando...")
        self._lbl_status_cab.setStyleSheet("color: #555; font-size: 11px;")
        lay_cab.addWidget(self._lbl_status_cab)
        raiz.addWidget(self._cab)

        # ── Corpo central (stack manual: troca de widgets) ───────────────
        self._corpo = QWidget()
        self._lay_corpo = QVBoxLayout(self._corpo)
        self._lay_corpo.setContentsMargins(0, 0, 0, 0)
        self._lay_corpo.setSpacing(0)
        raiz.addWidget(self._corpo, 1)

        self._tela_sem_venv  = self._criar_tela_sem_venv(fundo, texto, verde)
        self._tela_criando   = self._criar_tela_criando(fundo, painel, texto, verde)
        self._tela_pronta    = self._criar_tela_pronta(fundo, painel, texto, verde)

        for w in (self._tela_sem_venv, self._tela_criando, self._tela_pronta):
            self._lay_corpo.addWidget(w)
            w.hide()

    # ── Tela: sem venv ───────────────────────────────────────────────────

    # ⚠️  função grande (81 linhas)
    def _criar_tela_sem_venv(self, fundo, texto, verde) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {fundo};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(40, 32, 40, 32)
        lay.setSpacing(10)
        lay.addStretch()

        # ícone + título
        ico_g = QLabel()
        ico_g.setPixmap(icone_tema("mdi.snake").pixmap(40, 40))
        ico_g.setAlignment(Qt.AlignCenter)
        lay.addWidget(ico_g)

        lbl_t = QLabel("Ambiente _venv_hen_ não encontrado")
        lbl_t.setAlignment(Qt.AlignCenter)
        lbl_t.setStyleSheet(f"color: {texto}; font-size: 14px; font-weight: bold;")
        lay.addWidget(lbl_t)

        lay.addSpacing(2)

        # descrição
        lbl_d = QLabel(
            "Ambiente virtual isolado usado pelas bibliotecas internas da hen IDE.\n"
            "Não interfere com os projetos do usuário."
        )
        lbl_d.setAlignment(Qt.AlignCenter)
        lbl_d.setStyleSheet("color: #666; font-size: 10px;")
        lay.addWidget(lbl_d)

        lay.addSpacing(12)

        # ── Seleção de Python ─────────────────────────────────────────────
        lbl_pick = QLabel("Escolha o Python para criar a venv:")
        lbl_pick.setStyleSheet(f"color: {texto}; font-size: 11px; font-weight: bold;")
        lay.addWidget(lbl_pick)

        self._lst_python = QListWidget()
        self._lst_python.setFixedHeight(110)
        self._lst_python.setStyleSheet(
            "QListWidget { background: #0a0f0a; color: #e0e0e0; "
            "border: 1px solid #1a3a1a; border-radius: 4px; "
            "font-size: 10px; font-family: monospace; }"
            "QListWidget::item { padding: 3px 6px; }"
            "QListWidget::item:selected { background: #1a3a1a; color: #4ec994; }"
            "QListWidget::item:hover { background: #0d1a0d; }"
        )
        self._lst_python.itemClicked.connect(self._ao_selecionar_python)
        lay.addWidget(self._lst_python)

        # caminho da venv que será criada
        lbl_path = QLabel(f"Destino: {self._venv_pasta()}")
        lbl_path.setStyleSheet(
            "color: #4ec994; font-size: 10px; font-family: monospace; "
            "background: #0d1a0d; border-radius: 4px; padding: 3px 8px;"
        )
        lay.addWidget(lbl_path)

        lay.addSpacing(10)

        # botão criar
        self._btn_criar = QPushButton("  Criar _venv_hen_")
        self._btn_criar.setIcon(icone_tema("mdi.plus-circle-outline"))
        self._btn_criar.setIconSize(QSize(18, 18))
        self._btn_criar.setFixedSize(220, 36)
        self._btn_criar.setEnabled(False)   # habilitado quando a busca achar Python
        self._btn_criar.setStyleSheet(
            f"QPushButton {{"
            f"  background: #1a3a1a; color: {verde}; font-size: 12px; font-weight: bold;"
            f"  border: 1px solid #2a5a2a; border-radius: 6px;"
            f"}}"
            f"QPushButton:hover {{ background: #2a4a2a; }}"
            f"QPushButton:pressed {{ background: #0d2a0d; }}"
            f"QPushButton:disabled {{ background: #0d1a0d; color: #2a4a2a; border-color: #0d1a0d; }}"
        )
        self._btn_criar.clicked.connect(self._iniciar_criacao)
        lay.addWidget(self._btn_criar, alignment=Qt.AlignCenter)

        lay.addStretch()

        return w

    # ── Tela: criando ────────────────────────────────────────────────────

    def _criar_tela_criando(self, fundo, painel, texto, verde) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {fundo};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # barra de progresso + status
        barra_w = QWidget()
        barra_w.setFixedHeight(40)
        barra_w.setStyleSheet(f"background: {painel};")
        lay_b = QHBoxLayout(barra_w)
        lay_b.setContentsMargins(12, 6, 12, 6)
        lay_b.setSpacing(10)

        self._prog = QProgressBar()
        self._prog.setRange(0, 0)   # indeterminado
        self._prog.setFixedHeight(10)
        self._prog.setStyleSheet(
            "QProgressBar { background: #1a1a1a; border-radius: 5px; border: none; }"
            f"QProgressBar::chunk {{ background: {verde}; border-radius: 5px; }}"
        )
        lay_b.addWidget(self._prog, 1)

        self._lbl_etapa = QLabel("Iniciando...")
        self._lbl_etapa.setFixedWidth(200)
        self._lbl_etapa.setStyleSheet(f"color: {verde}; font-size: 10px;")
        lay_b.addWidget(self._lbl_etapa)

        lay.addWidget(barra_w)

        # log em tempo real
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setStyleSheet(
            f"QTextEdit {{ background: #050505; color: #888; border: none; "
            f"font-family: monospace; font-size: 10px; padding: 8px; }}"
        )
        lay.addWidget(self._log, 1)

        return w

    # ── Tela: pronta ─────────────────────────────────────────────────────

    # ⚠️  função grande (180 linhas)
    def _criar_tela_pronta(self, fundo, painel, texto, verde) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {fundo};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── faixa de info ────────────────────────────────────────────────
        info_w = QWidget()
        info_w.setFixedHeight(40)
        info_w.setStyleSheet("background: #0d1a0d;")
        lay_i = QHBoxLayout(info_w)
        lay_i.setContentsMargins(14, 0, 14, 0)
        lay_i.setSpacing(20)

        self._lbl_python_ver = QLabel("Python —")
        self._lbl_python_ver.setStyleSheet(
            f"color: {verde}; font-size: 11px; font-family: monospace;"
        )
        lay_i.addWidget(self._lbl_python_ver)

        self._lbl_n_pacotes = QLabel("Carregando...")
        self._lbl_n_pacotes.setStyleSheet("color: #888; font-size: 11px;")
        lay_i.addWidget(self._lbl_n_pacotes)
        lay_i.addStretch()

        btn_explorer = QPushButton("📂  Abrir pasta")
        btn_explorer.setFixedHeight(26)
        btn_explorer.setStyleSheet(
            "QPushButton { background: transparent; color: #555; border: none; font-size: 10px; }"
            "QPushButton:hover { color: #888; }"
        )
        btn_explorer.clicked.connect(self._abrir_pasta)
        lay_i.addWidget(btn_explorer)

        btn_recriar = QPushButton("↺  Recriar")
        btn_recriar.setFixedHeight(26)
        btn_recriar.setStyleSheet(
            "QPushButton { background: transparent; color: #555; border: none; font-size: 10px; }"
            "QPushButton:hover { color: #f87070; }"
        )
        btn_recriar.clicked.connect(self._recriar)
        lay_i.addWidget(btn_recriar)

        lay.addWidget(info_w)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #1a1a1a;")
        lay.addWidget(sep)

        # ── área com scroll ──────────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(f"QScrollArea {{ background: {fundo}; border: none; }}")

        conteudo = QWidget()
        conteudo.setStyleSheet(f"background: {fundo};")
        lay_c = QVBoxLayout(conteudo)
        lay_c.setContentsMargins(14, 12, 14, 14)
        lay_c.setSpacing(8)

        # ── botões rápidos ────────────────────────────────────────────────
        lbl_sug = QLabel("Instalar rapidamente")
        lbl_sug.setStyleSheet(f"color: {texto}; font-size: 11px; font-weight: bold;")
        lay_c.addWidget(lbl_sug)

        grade = QWidget()
        lay_g = QHBoxLayout(grade)
        lay_g.setContentsMargins(0, 0, 0, 0)
        lay_g.setSpacing(6)
        self._btns_sug: list[QPushButton] = []
        for nome_exib, nome_pip, descricao in _PACOTES_SUGERIDOS:
            btn = QPushButton(nome_exib)
            btn.setFixedHeight(26)
            btn.setStyleSheet(
                "QPushButton { background: #0d1a0d; color: #4ec994; "
                "border: 1px solid #1a3a1a; border-radius: 4px; "
                "font-size: 10px; padding: 0 8px; }"
                "QPushButton:hover { background: #1a2a1a; }"
                "QPushButton:disabled { color: #2a5a2a; border-color: #0d140d; }"
            )
            btn.setToolTip(f"{descricao}\n\npip install {nome_pip}")
            btn.clicked.connect(lambda _=False, p=nome_pip: self._instalar_livre_nome(p))
            lay_g.addWidget(btn)
            self._btns_sug.append(btn)
        lay_g.addStretch()
        lay_c.addWidget(grade)

        # ── mini terminal de instalação ───────────────────────────────────
        self._terminal_input = QPlainTextEdit()
        self._terminal_input.setPlaceholderText(
            "pip install requests\npip install numpy pandas"
        )
        self._terminal_input.setFixedHeight(52)
        self._terminal_input.setStyleSheet(
            "QPlainTextEdit { background: #050a05; color: #4ec994; "
            "border: 1px solid #1a3a1a; border-radius: 4px; "
            "padding: 4px 8px; font-size: 11px; font-family: monospace; }"
            "QPlainTextEdit:focus { border-color: #2a5a2a; }"
        )
        lay_c.addWidget(self._terminal_input)

        # ── botões Instalar + Cancelar ────────────────────────────────────
        lay_btn = QHBoxLayout()
        lay_btn.setSpacing(6)
        lay_btn.setContentsMargins(0, 0, 0, 0)

        self._btn_instalar = QPushButton("▶  Instalar")
        self._btn_instalar.setFixedHeight(26)
        self._btn_instalar.setStyleSheet(
            f"QPushButton {{ background: #1a3a1a; color: {verde}; "
            f"border: 1px solid #2a5a2a; border-radius: 4px; "
            f"font-size: 11px; padding: 0 14px; }}"
            f"QPushButton:hover {{ background: #2a4a2a; }}"
            f"QPushButton:disabled {{ background: #0d1a0d; color: #2a4a2a; border-color: #0d1a0d; }}"
        )
        self._btn_instalar.clicked.connect(self._instalar_livre)
        lay_btn.addWidget(self._btn_instalar)

        self._btn_cancelar = QPushButton("■  Cancelar")
        self._btn_cancelar.setFixedHeight(26)
        self._btn_cancelar.setStyleSheet(
            "QPushButton { background: #2a1a1a; color: #f87070; "
            "border: 1px solid #5a2a2a; border-radius: 4px; "
            "font-size: 11px; padding: 0 14px; }"
            "QPushButton:hover { background: #3a1a1a; }"
        )
        self._btn_cancelar.clicked.connect(self._cancelar_op)
        self._btn_cancelar.hide()
        lay_btn.addWidget(self._btn_cancelar)
        lay_btn.addStretch()
        lay_c.addLayout(lay_btn)

        # ── log inline (oculto até o 1º uso) ─────────────────────────────
        self._log_inline = QTextEdit()
        self._log_inline.setReadOnly(True)
        self._log_inline.setFixedHeight(88)
        self._log_inline.setStyleSheet(
            "QTextEdit { background: #050505; color: #888; "
            "border: 1px solid #1a1a1a; border-radius: 4px; "
            "font-family: monospace; font-size: 10px; padding: 4px; }"
        )
        self._log_inline.hide()
        lay_c.addWidget(self._log_inline)

        # ── pacotes instalados ────────────────────────────────────────────
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet("color: #1a1a1a;")
        lay_c.addWidget(sep2)

        lbl_ins = QLabel("Pacotes instalados")
        lbl_ins.setStyleSheet(f"color: {texto}; font-size: 11px; font-weight: bold;")
        lay_c.addWidget(lbl_ins)

        self._lista_instalados = QWidget()
        self._lista_instalados.setStyleSheet(f"background: {fundo};")
        self._lay_lista = QGridLayout(self._lista_instalados)
        self._lay_lista.setContentsMargins(0, 2, 0, 2)
        self._lay_lista.setHorizontalSpacing(6)
        self._lay_lista.setVerticalSpacing(2)
        # 6 colunas físicas: nome_A | ver_A | del_A | sep | nome_B | ver_B | del_B
        self._lay_lista.setColumnStretch(0, 1)   # nome A
        self._lay_lista.setColumnMinimumWidth(1, 52)  # ver A
        self._lay_lista.setColumnMinimumWidth(2, 20)  # × A
        self._lay_lista.setColumnMinimumWidth(3, 12)  # separador central
        self._lay_lista.setColumnStretch(4, 1)   # nome B
        self._lay_lista.setColumnMinimumWidth(5, 52)  # ver B
        self._lay_lista.setColumnMinimumWidth(6, 20)  # × B
        lay_c.addWidget(self._lista_instalados)

        self._terminal_input.textChanged.connect(self._ao_texto_terminal_mudou)

        lay_c.addStretch()
        scroll.setWidget(conteudo)
        lay.addWidget(scroll, 1)

        return w

    # ── Controle de estados ───────────────────────────────────────────────

    def _mostrar_estado(self):
        if self._venv_existe():
            self._ir_para("pronto")
            self._carregar_info_venv()
        else:
            self._ir_para("sem_venv")
            self._iniciar_busca_python()
            self._lbl_status_cab.setText("não encontrado")
            self._lbl_status_cab.setStyleSheet("color: #f87070; font-size: 11px;")

    def _ir_para(self, estado: str):
        mapa = {
            "sem_venv": self._tela_sem_venv,
            "criando":  self._tela_criando,
            "pronto":   self._tela_pronta,
        }
        for w in mapa.values():
            w.hide()
        mapa[estado].show()

    # ── Criação da venv ───────────────────────────────────────────────────

    def _iniciar_busca_python(self):
        """Dispara a busca de Pythons no sistema em background."""
        self._lst_python.clear()
        item_buscando = QListWidgetItem("  Buscando interpreters Python...")
        item_buscando.setForeground(Qt.GlobalColor.gray)
        item_buscando.setFlags(Qt.ItemFlag.NoItemFlags)
        self._lst_python.addItem(item_buscando)
        self._btn_criar.setEnabled(False)

        if self._buscador and self._buscador.isRunning():

            return

        self._buscador = _BuscadorPython(self)
        self._buscador.encontrado.connect(self._ao_python_encontrado)
        self._buscador.concluido.connect(self._ao_busca_concluida)
        self._buscador.start()

    def _ao_python_encontrado(self, exe: str, versao: str):
        """Adiciona Python encontrado à lista — chamado pela thread."""
        # Remove o item "Buscando..." na primeira adição
        if (self._lst_python.count() == 1
                and not (self._lst_python.item(0).flags() & Qt.ItemFlag.ItemIsSelectable)):
            self._lst_python.clear()

        label = f"  Python {versao}    {exe}"
        item  = QListWidgetItem(label)
        item.setData(Qt.ItemDataRole.UserRole, exe)
        item.setForeground(Qt.GlobalColor.white)
        self._lst_python.addItem(item)

        # Seleciona o primeiro automaticamente
        if self._lst_python.count() == 1:
            self._lst_python.setCurrentRow(0)
            self._python_selecionado = exe

    def _ao_busca_concluida(self):
        """Chamado quando a thread termina a varredura."""
        if self._lst_python.count() == 0:
            item = QListWidgetItem("  Nenhum Python encontrado no sistema.")
            item.setForeground(Qt.GlobalColor.red)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self._lst_python.addItem(item)
            self._btn_criar.setEnabled(False)
            log.aviso(_ARQ, "_ao_busca_concluida", "nenhum Python encontrado no sistema")
        else:
            self._btn_criar.setEnabled(True)

    def _ao_selecionar_python(self, item: QListWidgetItem):
        """Usuário clicou em um item da lista."""
        exe = item.data(Qt.ItemDataRole.UserRole)
        if exe:
            self._python_selecionado = exe

    def _iniciar_criacao(self):
        self._log.clear()
        self._etapa = 0
        self._ir_para("criando")
        self._lbl_status_cab.setText("criando...")
        self._lbl_status_cab.setStyleSheet("color: #e6c547; font-size: 11px;")
        self._lbl_etapa.setText("Criando ambiente virtual...")
        self._log_linha(f"▶  {os.path.basename(self._python_selecionado)} -m venv {self._venv_pasta()}")
        self._executar(self._python_selecionado, ["-m", "venv", self._venv_pasta()])

    def _executar(self, programa: str, args: list[str]):
        if self._processo:
            self._processo.kill()
            self._processo = None

        proc = QProcess(self)
        proc.setProgram(programa)
        proc.setArguments(args)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self._ao_ler_saida)
        proc.finished.connect(self._ao_terminar)
        self._processo = proc
        proc.start()

    def _ao_ler_saida(self):
        if not self._processo:

            return

        raw = bytes(self._processo.readAllStandardOutput()).decode("utf-8", errors="replace")
        for linha in raw.splitlines():
            linha = linha.strip()
            if linha:
                self._log_linha(linha)

    def _ao_terminar(self, codigo: int, _status):
        if codigo != 0:
            self._log_linha(f"\n✗  Etapa {self._etapa + 1} falhou (código {codigo})")
            self._lbl_etapa.setText("Erro na criação")
            self._lbl_status_cab.setText("erro")
            self._lbl_status_cab.setStyleSheet("color: #f87070; font-size: 11px;")
            log.aviso(_ARQ, "_ao_terminar", f"etapa {self._etapa} falhou com código {codigo}")

            return

        self._etapa += 1

        if self._etapa == 1:
            # venv criada → instala pip/setuptools/wheel
            self._lbl_etapa.setText("Instalando pip + setuptools...")
            pip_args = ["-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel", "--quiet"]
            self._log_linha("\n▶  pip install --upgrade pip setuptools wheel")
            self._executar(self._python_venv(), pip_args)

        elif self._etapa == 2:
            if self._lib_extra:
                # instalando lib extra solicitada pelo usuário
                self._lbl_etapa.setText(f"Instalando {self._lib_extra}...")
                self._log_linha(f"\n▶  pip install {self._lib_extra}")
                self._executar(self._python_venv(), ["-m", "pip", "install", self._lib_extra])
                self._etapa = 3   # próximo término → concluído
            else:
                self._concluido()

        else:
            self._concluido()

    def _concluido(self):
        self._processo = None
        self._lib_extra = ""
        self._log_linha("\n✓  Concluído!")
        self._lbl_etapa.setText("✓  Pronto")
        self._prog.setRange(0, 1)
        self._prog.setValue(1)
        self._ir_para("pronto")
        self._lbl_status_cab.setText("✓  Ativo")
        self._lbl_status_cab.setStyleSheet("color: #4ec994; font-size: 11px;")
        self._carregar_info_venv()
        self.venv_criada.emit()
        self._host.show_status("Venv compartilhada criada.", 4000)
        log.ok(_ARQ, "_concluido", "_venv_hen_ criada com sucesso")

    def _log_linha(self, texto: str):
        self._log.append(texto)
        self._log.ensureCursorVisible()

    # ── Tela pronta: ações ────────────────────────────────────────────────

    def _carregar_info_venv(self):
        """Lê a versão do Python e lista os pacotes instalados."""
        py = self._python_venv()
        if not os.path.isfile(py):

            return

        # versão Python
        proc_ver = QProcess(self)
        proc_ver.setProgram(py)
        proc_ver.setArguments(["--version"])
        proc_ver.setProcessChannelMode(QProcess.MergedChannels)
        proc_ver.finished.connect(lambda: self._ao_ver_python(proc_ver))
        proc_ver.start()

        # lista de pacotes
        proc_pkg = QProcess(self)
        proc_pkg.setProgram(py)
        proc_pkg.setArguments(["-m", "pip", "list", "--format=columns"])
        proc_pkg.setProcessChannelMode(QProcess.MergedChannels)
        proc_pkg.finished.connect(lambda: self._ao_listar_pacotes(proc_pkg))
        proc_pkg.start()

        self._lbl_status_cab.setText("✓  Ativo")
        self._lbl_status_cab.setStyleSheet("color: #4ec994; font-size: 11px;")

    def _ao_ver_python(self, proc: QProcess):
        saida = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
        self._lbl_python_ver.setText(saida or "Python —")

    # ⚠️  função grande (63 linhas)
    def _ao_listar_pacotes(self, proc: QProcess):
        saida = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        linhas = [l.strip() for l in saida.splitlines() if l.strip() and not l.startswith("-")]
        linhas = [l for l in linhas if not l.lower().startswith("package")]

        # remove widgets antigos imediatamente (setParent(None) antes de deleteLater)
        while self._lay_lista.count():
            item = self._lay_lista.takeAt(0)
            if item and item.widget():
                w = item.widget()
                w.setParent(None)
                w.deleteLater()

        # reconstrói em 2 colunas — grid flat de 6 colunas físicas
        # col: 0=nome_A  1=ver_A  2=×A  3=sep  4=nome_B  5=ver_B  6=×B
        for idx, linha in enumerate(linhas):
            partes = linha.split()
            if not partes:
                continue
            nome   = partes[0]
            versao = partes[1] if len(partes) > 1 else ""

            grid_row  = idx // 2
            col_base  = 0 if idx % 2 == 0 else 4  # A=0, B=4

            lbl_pkg = QLabel(nome)
            lbl_pkg.setStyleSheet(
                "color: #6ec994; font-size: 10px; font-family: monospace;"
            )
            self._lay_lista.addWidget(lbl_pkg, grid_row, col_base)

            lbl_ver = QLabel(versao)
            lbl_ver.setStyleSheet(
                "color: #555; font-size: 10px; font-family: monospace;"
            )
            self._lay_lista.addWidget(lbl_ver, grid_row, col_base + 1)

            btn_del = QPushButton("×")
            btn_del.setFixedSize(18, 16)
            btn_del.setToolTip(f"Desinstalar {nome}")
            btn_del.setStyleSheet(
                "QPushButton { background: transparent; color: #888; border: none; "
                "font-size: 13px; font-weight: bold; padding: 0; }"
                "QPushButton:hover { color: #f87070; }"
            )
            btn_del.clicked.connect(lambda _=False, n=nome: self._desinstalar(n))
            self._lay_lista.addWidget(btn_del, grid_row, col_base + 2)

        n = len(linhas)
        self._lbl_n_pacotes.setText(f"{n} pacote(s) instalado(s)")
        self._lista_instalados.adjustSize()

        # marca botões sugeridos já instalados (usa _PACOTES_SUGERIDOS como fonte)
        # nome_pip pode ter versão pinada (ex: "sounddevice==0.5.5") — extrai só o nome
        nomes_instalados = {l.split()[0].lower() for l in linhas if l.split()}
        for btn, (_, nome_pip, descricao) in zip(self._btns_sug, _PACOTES_SUGERIDOS):
            nome_base = nome_pip.split("==")[0].lower()
            if nome_base in nomes_instalados:
                btn.setEnabled(False)
                btn.setToolTip(f"✓ Já instalado\n\n{descricao}")
            else:
                btn.setEnabled(True)
                btn.setToolTip(f"{descricao}\n\npip install {nome_pip}")

    def _abrir_pasta(self):
        import subprocess
        os.makedirs(self._venv_pasta(), exist_ok=True)
        if os.name == "nt":
            os.startfile(self._venv_pasta())
        else:
            subprocess.Popen(["xdg-open", self._venv_pasta()])

    def _recriar(self):
        """Remove e recria o ambiente do zero."""
        import shutil
        if self._processo_op:
            self._processo_op.kill()
            self._processo_op = None
        if os.path.isdir(self._venv_pasta()):
            try:
                shutil.rmtree(self._venv_pasta())
                log.ok(_ARQ, "_recriar", "pasta antiga removida")
            except Exception as e:
                log.aviso(_ARQ, "_recriar", f"erro ao remover: {e}")

                return

        while self._lay_lista.count():
            item = self._lay_lista.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self._lbl_n_pacotes.setText("Carregando...")
        self._lbl_python_ver.setText("Python —")
        self._log_inline.hide()
        self._btn_cancelar.hide()
        self._btn_instalar.setEnabled(True)
        self._iniciar_criacao()

    # ── Instalação e desinstalação inline ────────────────────────────────

    def _ao_texto_terminal_mudou(self):
        """Atualiza rótulo do botão conforme o texto digitado."""
        texto = self._terminal_input.toPlainText().lower()
        if "uninstall" in texto:
            self._btn_instalar.setText("▶  Desinstalar")
        else:
            self._btn_instalar.setText("▶  Instalar")

    def _instalar_livre(self):
        """Lê o terminal input, detecta install/uninstall e executa."""
        texto = self._terminal_input.toPlainText().strip()
        if not texto or not self._venv_existe():

            return

        is_uninstall = "uninstall" in texto.lower()
        palavras_skip = {"pip", "install", "uninstall"}
        nomes: list[str] = []
        for linha in texto.splitlines():
            for tok in linha.split():
                if tok.lower() not in palavras_skip:
                    nomes.append(tok)
        if not nomes:

            return

        self._terminal_input.clear()
        self._btn_instalar.setText("▶  Instalar")
        if is_uninstall:
            self._desinstalar(*nomes)
        else:
            self._instalar_livre_nome(*nomes)

    def _instalar_livre_nome(self, *nomes: str):
        """Instala um ou mais pacotes com log inline — sem trocar de tela."""
        if not self._venv_existe():

            return

        self._nome_op = " ".join(nomes)
        self._log_inline.clear()
        self._log_inline.show()
        self._log_inline_linha(f"▶  pip install {self._nome_op}")
        self._btn_instalar.setEnabled(False)
        self._btn_cancelar.show()
        for btn in self._btns_sug:
            btn.setEnabled(False)
        self._lbl_status_cab.setText("instalando...")
        self._lbl_status_cab.setStyleSheet("color: #e6c547; font-size: 11px;")

        if self._processo_op:
            self._processo_op.kill()
        proc = QProcess(self)
        proc.setProgram(self._python_venv())
        proc.setArguments(["-m", "pip", "install"] + list(nomes))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(lambda: self._ao_ler_op(proc))
        proc.finished.connect(self._ao_terminar_op)
        self._processo_op = proc
        proc.start()
        log.info(_ARQ, "_instalar_livre_nome", f"pip install {self._nome_op}")

    def _desinstalar(self, *nomes: str):
        """Desinstala um ou mais pacotes com log inline — sem trocar de tela."""
        if not nomes or not self._venv_existe():

            return

        self._nome_op = " ".join(nomes)
        self._log_inline.clear()
        self._log_inline.show()
        self._log_inline_linha(f"▶  pip uninstall -y {self._nome_op}")
        self._btn_instalar.setEnabled(False)
        self._btn_cancelar.show()
        for btn in self._btns_sug:
            btn.setEnabled(False)
        self._lbl_status_cab.setText("desinstalando...")
        self._lbl_status_cab.setStyleSheet("color: #e6c547; font-size: 11px;")

        if self._processo_op:
            self._processo_op.kill()
        proc = QProcess(self)
        proc.setProgram(self._python_venv())
        proc.setArguments(["-m", "pip", "uninstall", "-y"] + list(nomes))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(lambda: self._ao_ler_op(proc))
        proc.finished.connect(self._ao_terminar_op)
        self._processo_op = proc
        proc.start()
        log.info(_ARQ, "_desinstalar", f"pip uninstall {self._nome_op}")

    def _cancelar_op(self):
        """Para o pip em execução imediatamente."""
        if self._processo_op:
            self._processo_op.kill()
            self._processo_op = None
        self._log_inline_linha("\n■  Cancelado.")
        self._btn_cancelar.hide()
        self._btn_instalar.setEnabled(True)
        self._lbl_status_cab.setText("✓  Ativo")
        self._lbl_status_cab.setStyleSheet("color: #4ec994; font-size: 11px;")
        self._carregar_info_venv()

    def _ao_ler_op(self, proc: QProcess):
        """Lê stdout do pip e escreve no log inline."""
        raw = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        for linha in raw.splitlines():
            linha = linha.strip()
            if linha:
                self._log_inline_linha(linha)

    def _ao_terminar_op(self, codigo: int, _status):
        """Handler final de install/uninstall."""
        self._processo_op = None
        if codigo == 0:
            self._log_inline_linha("\n✓  Concluído.")
        else:
            self._log_inline_linha(f"\n✗  Falha (código {codigo})")
            log.aviso(_ARQ, "_ao_terminar_op", f"código {codigo} — {self._nome_op}")
        self._btn_cancelar.hide()
        self._btn_instalar.setEnabled(True)
        self._lbl_status_cab.setText("✓  Ativo")
        self._lbl_status_cab.setStyleSheet("color: #4ec994; font-size: 11px;")
        self._carregar_info_venv()

    def _log_inline_linha(self, texto: str):
        self._log_inline.append(texto)
        self._log_inline.ensureCursorVisible()
