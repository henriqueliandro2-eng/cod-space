# 📁 _TERMINAIS_/painel_venv_hen.py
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
    1. python -m venv <host.shared_venv_path()>
    2. pip install --upgrade pip setuptools wheel
    3. (opcional) instalar libs extras solicitadas pelo usuário
"""

from __future__ import annotations
import os
import sys
from PySide6.QtCore import QProcess, Qt, QSize, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from LOG_.log import log
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from _NUCLEO_.contratos import CapabilityUnavailable
_ARQ = "painel_venv_hen.py"

# Pacotes sugeridos para instalação rápida (nome_exibição, nome_pip)
_PACOTES_SUGERIDOS: list[tuple[str, str]] = [
    ("SpeechRecognition", "SpeechRecognition"),
    ("sounddevice",       "sounddevice"),
    ("PyAudio",           "PyAudio"),
    ("TTS (Coqui)",       "TTS"),
    ("pyttsx3",           "pyttsx3"),
    ("openai-whisper",    "openai-whisper"),
]

class PainelVenvhen(QWidget):
    """Painel legado; caminhos e tema chegam pelo ExecutableHost."""

    venv_criada = Signal()   # emitido quando a criação terminar com sucesso

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self._host = host
        self._processo: QProcess | None = None
        self._etapa    = 0         # 0=venv, 1=pip base, 2=lib extra
        self._lib_extra = ""       # pip name da lib sendo instalada
        self._construir_ui()
        self._mostrar_estado()

    def _venv_pasta(self) -> str:
        caminho = self._host.shared_venv_path()
        if isinstance(caminho, CapabilityUnavailable):
            raise RuntimeError(caminho.message)
        return caminho

    def _python_venv(self) -> str:
        scripts = "Scripts" if os.name == "nt" else "bin"
        executable = "python.exe" if os.name == "nt" else "python"
        return os.path.join(self._venv_pasta(), scripts, executable)

    def _venv_existe(self) -> bool:
        return os.path.isfile(self._python_venv())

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

    # ⚠️  função grande (65 linhas)
    def _criar_tela_sem_venv(self, fundo, texto, verde) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {fundo};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(40, 40, 40, 40)
        lay.setSpacing(12)
        lay.addStretch()

        # ícone grande
        ico_g = QLabel()
        ico_g.setPixmap(icone_tema("mdi.snake").pixmap(48, 48))
        ico_g.setAlignment(Qt.AlignCenter)
        lay.addWidget(ico_g)

        # título
        lbl_t = QLabel("Ambiente _venv_hen_ não encontrado")
        lbl_t.setAlignment(Qt.AlignCenter)
        lbl_t.setStyleSheet(f"color: {texto}; font-size: 14px; font-weight: bold;")
        lay.addWidget(lbl_t)

        lay.addSpacing(4)

        # descrição
        desc = (
            "Este ambiente virtual isolado é usado pelas bibliotecas internas\n"
            "da hen IDE — microfone, síntese de voz e reconhecimento de fala.\n\n"
            "Ele não interfere com os projetos do usuário."
        )
        lbl_d = QLabel(desc)
        lbl_d.setAlignment(Qt.AlignCenter)
        lbl_d.setStyleSheet("color: #888; font-size: 11px;")
        lay.addWidget(lbl_d)

        lay.addSpacing(8)

        # caminho
        lbl_path = QLabel(self._venv_pasta())
        lbl_path.setAlignment(Qt.AlignCenter)
        lbl_path.setStyleSheet(
            "color: #4ec994; font-size: 10px; font-family: monospace; "
            "background: #0d1a0d; border-radius: 4px; padding: 4px 12px;"
        )
        lay.addWidget(lbl_path)

        lay.addSpacing(16)

        # botão criar
        self._btn_criar = QPushButton("  Criar _venv_hen_")
        self._btn_criar.setIcon(icone_tema("mdi.plus-circle-outline"))
        self._btn_criar.setIconSize(QSize(18, 18))
        self._btn_criar.setFixedSize(220, 38)
        self._btn_criar.setStyleSheet(
            f"QPushButton {{"
            f"  background: #1a3a1a; color: {verde}; font-size: 12px; font-weight: bold;"
            f"  border: 1px solid #2a5a2a; border-radius: 6px;"
            f"}}"
            f"QPushButton:hover {{ background: #2a4a2a; }}"
            f"QPushButton:pressed {{ background: #0d2a0d; }}"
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

    # ⚠️  função grande (109 linhas)
    def _criar_tela_pronta(self, fundo, painel, texto, verde) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background: {fundo};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # faixa de informações
        info_w = QWidget()
        info_w.setFixedHeight(40)
        info_w.setStyleSheet(f"background: #0d1a0d;")
        lay_i = QHBoxLayout(info_w)
        lay_i.setContentsMargins(14, 0, 14, 0)
        lay_i.setSpacing(20)

        self._lbl_python_ver = QLabel("Python —")
        self._lbl_python_ver.setStyleSheet(f"color: {verde}; font-size: 11px; font-family: monospace;")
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

        # área principal (pacotes sugeridos + instalados)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(f"QScrollArea {{ background: {fundo}; border: none; }}")

        conteudo = QWidget()
        conteudo.setStyleSheet(f"background: {fundo};")
        lay_c = QVBoxLayout(conteudo)
        lay_c.setContentsMargins(16, 16, 16, 16)
        lay_c.setSpacing(16)

        # pacotes sugeridos
        lbl_sug = QLabel("Instalar rapidamente")
        lbl_sug.setStyleSheet(f"color: {texto}; font-size: 11px; font-weight: bold;")
        lay_c.addWidget(lbl_sug)

        grade = QWidget()
        lay_g = QHBoxLayout(grade)
        lay_g.setContentsMargins(0, 0, 0, 0)
        lay_g.setSpacing(8)
        self._btns_sug: list[QPushButton] = []
        for nome_exib, nome_pip in _PACOTES_SUGERIDOS:
            btn = QPushButton(nome_exib)
            btn.setFixedHeight(28)
            btn.setStyleSheet(
                "QPushButton { background: #0d1a0d; color: #4ec994; "
                "border: 1px solid #1a3a1a; border-radius: 4px; font-size: 10px; padding: 0 8px; }"
                "QPushButton:hover { background: #1a2a1a; }"
                "QPushButton:disabled { color: #2a5a2a; border-color: #1a2a1a; }"
            )
            btn.setToolTip(f"pip install {nome_pip}")
            btn.clicked.connect(lambda _=False, p=nome_pip, b=btn: self._instalar_lib(p, b))
            lay_g.addWidget(btn)
            self._btns_sug.append(btn)
        lay_g.addStretch()
        lay_c.addWidget(grade)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet("color: #1a1a1a;")
        lay_c.addWidget(sep2)

        # pacotes instalados
        lbl_ins = QLabel("Pacotes instalados")
        lbl_ins.setStyleSheet(f"color: {texto}; font-size: 11px; font-weight: bold;")
        lay_c.addWidget(lbl_ins)

        self._lbl_instalados = QLabel("Carregando...")
        self._lbl_instalados.setStyleSheet("color: #555; font-size: 10px; font-family: monospace;")
        self._lbl_instalados.setWordWrap(True)
        self._lbl_instalados.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay_c.addWidget(self._lbl_instalados)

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

    def _iniciar_criacao(self):
        self._log.clear()
        self._etapa = 0
        self._ir_para("criando")
        self._lbl_status_cab.setText("criando...")
        self._lbl_status_cab.setStyleSheet("color: #e6c547; font-size: 11px;")
        self._lbl_etapa.setText("Criando ambiente virtual...")
        self._log_linha(f"▶  python -m venv {self._venv_pasta()}")
        self._executar(sys.executable, ["-m", "venv", self._venv_pasta()])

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

    def _ao_listar_pacotes(self, proc: QProcess):
        saida = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        linhas = [l.strip() for l in saida.splitlines() if l.strip() and not l.startswith("-")]
        # descarta header "Package    Version"
        linhas = [l for l in linhas if not l.lower().startswith("package")]
        n = len(linhas)
        self._lbl_n_pacotes.setText(f"{n} pacote(s) instalado(s)")
        self._lbl_instalados.setText("\n".join(linhas) or "(nenhum)")

        # marca botões já instalados
        nomes_instalados = {l.split()[0].lower() for l in linhas if l.split()}
        for btn in self._btns_sug:
            pip_name = btn.toolTip().replace("pip install ", "").lower()
            if pip_name in nomes_instalados:
                btn.setEnabled(False)
                btn.setToolTip(f"✓ {btn.text()} já instalado")

    def _instalar_lib(self, nome_pip: str, btn: QPushButton):
        if not self._venv_existe():

            return

        btn.setEnabled(False)
        self._lib_extra = nome_pip
        self._etapa = 1          # vai para o branch de lib extra
        self._log.clear()
        self._ir_para("criando")
        self._lbl_etapa.setText(f"Instalando {nome_pip}...")
        self._prog.setRange(0, 0)
        self._log_linha(f"▶  pip install {nome_pip}")
        self._executar(self._python_venv(), ["-m", "pip", "install", nome_pip])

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
        if os.path.isdir(self._venv_pasta()):
            try:
                shutil.rmtree(self._venv_pasta())
                log.ok(_ARQ, "_recriar", "pasta antiga removida")
            except Exception as e:
                log.aviso(_ARQ, "_recriar", f"erro ao remover: {e}")

                return

        self._lbl_instalados.setText("Carregando...")
        self._lbl_n_pacotes.setText("Carregando...")
        self._lbl_python_ver.setText("Python —")
        for btn in self._btns_sug:
            btn.setEnabled(True)
            pip_name = btn.toolTip().replace("pip install ", "")
            btn.setToolTip(f"pip install {pip_name}")
        self._iniciar_criacao()
