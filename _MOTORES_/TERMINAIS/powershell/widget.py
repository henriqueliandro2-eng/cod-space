"""Widget principal e composição dos mixins do terminal PowerShell."""

from ._shared import *
from .session import SessionMixin
from .commands import CommandsMixin
from .output import OutputMixin
from .input import InputMixin
from .servers import ServersMixin


class PowerShellTerminalWidget(
    SessionMixin,
    CommandsMixin,
    OutputMixin,
    InputMixin,
    ServersMixin,
    QWidget,
):
    navegar_para_erro = Signal(str, int)
    abrir_arquivo_solicitado = Signal(str)
    aviso_backend = Signal(str)

    def __init__(
        self,
        parent=None,
        project_path: str = None,
        terminal_host=None,
    ):
        from _MOTORES_.TERMINAIS.pty_backend import (
            TerminalOutputParser,
            novo_decodificador_utf8,
        )

        super().__init__(parent)
        self._terminal_host = terminal_host

        self._tema          = tema_global().dados()
        self._cor_fundo     = _cor(self._tema, "terminal", "fundo",          padrao="#000000")
        self._cor_texto     = _cor(self._tema, "terminal", "texto",          padrao="#f0e6c8")
        self._cor_cursor    = _cor(self._tema, "terminal", "cursor",         padrao="#26d3ed")
        self._cor_brilhante = _cor(self._tema, "terminal", "texto_brilhante",padrao="#ffffff")
        self._cores_ansi    = _montar_cores_ansi(self._tema)

        self.project_path = project_path
        self._input_start = 0
        self._terminal_id = str(uuid.uuid4())[:8]   # ID unico desta sessao
        self._servidores_rastreados: list = []       # cache local
        self._links_erro:    list[tuple[int, int, str, int]] = []
        self._links_url:     list[tuple[int, int, str]]       = []
        self._links_caminho: list[tuple[int, int, str]]       = []
        self._historico: list[str] = []
        self._hist_idx = -1
        self._ultimo_comando = ""
        self._ultimo_cmd_executado = ""  # nao zerado pelo eco; usado no rastreamento
        # DEPOIS
        self._suprimindo_setup      = True   # sempre suprime output inicial (encoding setup)
        self._buffer_setup          = ""
        self._projeto_para_mostrar  = ""
        self._venv_ativo            = False
        self._comando_tarefa        = ""   # comando a enviar após o setup concluir
        self._setup_concluido       = False  # guard: _mostrar_header_limpo já executou
        self._setup_iniciado        = False  # guard: set_project_path já foi disparado
        self._aguardando_prompt_natural  = False  # IMP-01: aguarda prompt natural do PS após HEN_SETUP_OK
        self._suprimindo_proximo_prompt  = False  # IMP-01: suprime o segundo prompt independente que o PS emite
        self._pty_backend = None
        self._pty_timer = None
        self._qprocess_sinais_ativos = None
        self._fallback_qprocess_ativando = False
        self._fallback_qprocess_setup_pendente = False
        self._qprocess_prompt_marker = None
        self._qprocess_prompt_buffer = ""
        self._setup_watchdog = QTimer(self)
        self._setup_watchdog.setSingleShot(True)
        self._setup_watchdog.setInterval(2500)
        self._setup_watchdog.timeout.connect(self._ao_timeout_setup)
        self._armar_watchdog_setup()
        self.aviso_backend.connect(self._avisar_fallback_sem_tty)
        self.destroyed.connect(self.encerrar_sessao)
        self.process = None
        self._stdout_decoder = novo_decodificador_utf8()
        self._stderr_decoder = novo_decodificador_utf8()
        self._pty_decoder = novo_decodificador_utf8()
        self._terminal_output_parser = TerminalOutputParser()
        self._terminal_output_line_start = 0
        self._terminal_output_column = 0
        self._pty_input_buffer = ""
        self._pty_input_cursor = 0

        self._cwd = project_path or None   # autocomplete: dir base p/ arquivos
        self._tab_ciclando = False         # autocomplete: sessão de ciclo de Tab ativa
        self._tab_matches: list = []       # candidatos da rodada atual
        self._tab_idx = -1                 # índice do candidato mostrado no momento
        self._tab_ini = 0                  # posição (doc) onde o prefixo começa
        self._tab_fim = 0                  # posição (doc) onde o texto inserido termina

        self._construir_ui()
        self._iniciar_processo()


    def _construir_ui(self):
        from CONFIGURA_.gerenciador_perfil import obter_nome_usuario
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._barra_ps = QWidget()
        self._barra_ps.setFixedHeight(26)
        _lay_barra = QHBoxLayout(self._barra_ps)
        _lay_barra.setContentsMargins(6, 0, 4, 0)
        _lay_barra.setSpacing(2)

        nome = obter_nome_usuario()
        self._lbl_barra = QLabel(f"PowerShell  ·  hen IDE  ·  {nome}")
        self._lbl_barra.setStyleSheet(
            "color: #555555; font-size: 10px; background: transparent;"
        )
        _lay_barra.addWidget(self._lbl_barra)
        _lay_barra.addStretch()

        _estilo_mini = (
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(255,255,255,0.07); }"
        )

        self._btn_copiar_ps = QPushButton()
        self._btn_copiar_ps.setIcon(icone_tema("mdi.content-copy"))
        self._btn_copiar_ps.setIconSize(QSize(14, 14))
        self._btn_copiar_ps.setFixedSize(22, 22)
        self._btn_copiar_ps.setToolTip("Copiar")
        self._btn_copiar_ps.setStyleSheet(_estilo_mini)
        self._btn_copiar_ps.clicked.connect(self._copiar_ps)

        self._btn_limpar_ps = QPushButton()
        self._btn_limpar_ps.setIcon(icone_tema("mdi.delete-sweep"))
        self._btn_limpar_ps.setIconSize(QSize(14, 14))
        self._btn_limpar_ps.setFixedSize(22, 22)
        self._btn_limpar_ps.setToolTip("Limpar")
        self._btn_limpar_ps.setStyleSheet(_estilo_mini)
        self._btn_limpar_ps.clicked.connect(self.limpar)

        _estilo_destruir = (
            "QPushButton { background: transparent; border: none; }"
            "QPushButton:hover { background: rgba(224,108,117,0.15); }"
        )
        self._btn_matar_localhost = QToolButton()
        self._btn_matar_localhost.setIcon(icone_tema("mdi.power-plug-off"))
        self._btn_matar_localhost.setIconSize(QSize(14, 14))
        self._btn_matar_localhost.setFixedSize(22, 22)
        self._btn_matar_localhost.setToolTip(
            "Servidores iniciados neste terminal\n"
            "Clique para ver e encerrar processos rastreados"
        )
        self._btn_matar_localhost.setStyleSheet(_estilo_destruir)
        self._btn_matar_localhost.setPopupMode(QToolButton.InstantPopup)
        self._menu_servidores = QMenu(self._btn_matar_localhost)
        self._btn_matar_localhost.setMenu(self._menu_servidores)
        self._menu_servidores.aboutToShow.connect(self._popular_menu_servidores)

        # ── botão Ctrl+F ─────────────────────────────────────────────
        self._btn_busca_ps = QPushButton()
        self._btn_busca_ps.setIcon(icone_tema("mdi.magnify"))
        self._btn_busca_ps.setIconSize(QSize(14, 14))
        self._btn_busca_ps.setFixedSize(22, 22)
        self._btn_busca_ps.setToolTip("Buscar no terminal  (Ctrl+F)")
        self._btn_busca_ps.setStyleSheet(_estilo_mini)
        self._btn_busca_ps.clicked.connect(self._toggle_busca)

        _lay_barra.addWidget(self._btn_busca_ps)
        _lay_barra.addWidget(self._btn_copiar_ps)
        _lay_barra.addWidget(self._btn_limpar_ps)
        _lay_barra.addWidget(self._btn_matar_localhost)
        layout.addWidget(self._barra_ps)

        # ── barra de busca (oculta por padrão) ───────────────────────
        self._barra_busca = QWidget()
        self._barra_busca.setFixedHeight(28)
        self._barra_busca.setVisible(False)
        _lay_busca = QHBoxLayout(self._barra_busca)
        _lay_busca.setContentsMargins(6, 2, 4, 2)
        _lay_busca.setSpacing(4)

        self._input_busca = QLineEdit()
        self._input_busca.setPlaceholderText("Buscar no terminal...")
        self._input_busca.setFixedHeight(20)
        self._input_busca.returnPressed.connect(self._buscar_proximo)
        # Estilo do campo: mesmas chaves do tema_global() usadas em barra_buscas.py
        _t          = tema_global()
        _inp_fundo  = _t.cor("interface.inputs",      self._cor_fundo)
        _inp_texto  = _t.cor("interface.texto",       self._cor_texto)
        _inp_borda  = _t.cor("interface.borda",       self._cor_fundo)
        _inp_foco   = _t.cor("interface.borda_foco",  self._cor_cursor)
        _inp_fraco  = _t.cor("interface.texto_fraco", self._cor_texto)
        _inp_hover  = _t.cor("interface.fundo_item_hover", self._cor_fundo)
        self._input_busca.setStyleSheet(
            f"QLineEdit {{"
            f"  background:{_inp_fundo}; color:{_inp_texto};"
            f"  border:1px solid {_inp_borda}; border-radius:3px;"
            f"  padding:1px 6px; font-size:11pt;"
            f"}}"
            f"QLineEdit:focus {{ border-color:{_inp_foco}; }}"
        )

        _estilo_nav = (
            f"QPushButton {{"
            f"  background:transparent; color:{_inp_fraco};"
            f"  border:none; border-radius:3px; padding:0 4px; font-size:11pt;"
            f"}}"
            f"QPushButton:hover {{ background:{_inp_hover}; color:{_inp_texto}; }}"
        )
        self._btn_busca_ant  = QPushButton("▲")
        self._btn_busca_prox = QPushButton("▼")
        self._btn_fechar_busca = QPushButton("✕")
        for _b in (self._btn_busca_ant, self._btn_busca_prox, self._btn_fechar_busca):
            _b.setFixedSize(22, 20)
            _b.setStyleSheet(_estilo_nav)
        self._btn_busca_ant.setToolTip("Anterior")
        self._btn_busca_prox.setToolTip("Próximo")
        self._btn_fechar_busca.setToolTip("Fechar busca  (Esc)")
        self._btn_busca_ant.clicked.connect(self._buscar_anterior)
        self._btn_busca_prox.clicked.connect(self._buscar_proximo)
        self._btn_fechar_busca.clicked.connect(lambda: self._barra_busca.setVisible(False))

        self._lbl_busca_info = QLabel("")
        self._lbl_busca_info.setStyleSheet(
            f"color:{_inp_fraco}; font-size:9pt;"
        )

        _lay_busca.addWidget(self._input_busca)
        _lay_busca.addWidget(self._btn_busca_ant)
        _lay_busca.addWidget(self._btn_busca_prox)
        _lay_busca.addWidget(self._lbl_busca_info)
        _lay_busca.addStretch()
        _lay_busca.addWidget(self._btn_fechar_busca)
        layout.addWidget(self._barra_busca)

        self.console = QTextEdit()
        self.console.setReadOnly(False)
        self._aplicar_estilo()
        self.console.installEventFilter(self)
        self.console.viewport().installEventFilter(self)
        layout.addWidget(self.console)


    def _copiar_ps(self):
        if self.console.textCursor().hasSelection():
            self.console.copy()
        else:
            self.console.selectAll()
            self.console.copy()


    def _aplicar_estilo(self):
        from CONFIGURA_ import FONTE_TERMINAL, TAMANHO_FONTE_TERMINAL
        try:
            from CONFIGURA_.gerenciador_configurar import config_global
            _fonte = config_global().obter("terminal", "fonte", FONTE_TERMINAL)
            _pt    = int(config_global().obter("terminal", "tamanho_fonte", TAMANHO_FONTE_TERMINAL))
        except Exception:
            _fonte = FONTE_TERMINAL
            _pt    = TAMANHO_FONTE_TERMINAL

        self.console.setStyleSheet(f"""
            QTextEdit {{
                background-color: {self._cor_fundo};
                color: {self._cor_texto};
                border: none;
                font-family: '{_fonte}';
                font-size: {_pt}pt;
                selection-background-color: {self._cor_cursor};
                selection-color: {self._cor_fundo};
            }}
        """)
        # Paleta: garante contraste no bloco de cursor
        from PySide6.QtGui import QPalette
        pal = self.console.palette()
        pal.setColor(QPalette.Highlight,     QColor(self._cor_cursor))
        pal.setColor(QPalette.HighlightedText, QColor(self._cor_fundo))
        self.console.setPalette(pal)
        # IMP-02: cursor de bloco (estilo terminal clássico)
        # setCursorWidth define a largura visual do cursor — um char = bloco sólido
        _fm = self.console.fontMetrics()
        self.console.setCursorWidth(_fm.averageCharWidth())


    def atualizar_tema(self, tema: dict = None):
        """Chamado pelo hot-reload do gerenciador_tema."""
        self._tema          = tema_global().dados()
        self._cor_fundo     = _cor(self._tema, "terminal", "fundo",          padrao="#000000")
        self._cor_texto     = _cor(self._tema, "terminal", "texto",          padrao="#f0e6c8")
        self._cor_cursor    = _cor(self._tema, "terminal", "cursor",         padrao="#26d3ed")
        self._cor_brilhante = _cor(self._tema, "terminal", "texto_brilhante",padrao="#ffffff")
        self._cores_ansi    = _montar_cores_ansi(self._tema)
        self._aplicar_estilo()


    @staticmethod
    def _traduzir_saida_sem_prompt(text):
        partes = re.split(r"(\r\n|\n|\r)", text)
        resultado = []
        for parte in partes:
            if parte in {"\r\n", "\n", "\r"} or PowerShellTerminalWidget._eh_prompt_powershell(parte):
                resultado.append(parte)
            else:
                resultado.append(
                    traduzir(parte, contexto="TERMINAIS/PowerShell")
                )
        return "".join(resultado)


    @staticmethod
    def _eh_prompt_powershell(linha: str) -> bool:
        texto = linha.lstrip()
        if "> " not in texto and not texto.endswith(">"):
            return False
        if texto.startswith(("PS ", "(.venv) PS ", "(")):
            return True
        return bool(re.fullmatch(r"\([^)]+\)\s+PS\s+.+>\s*", texto))


    def _mostrar_prompt_qprocess(self, cwd=None):
        caminho = cwd or self._cwd or self.project_path or os.getcwd()
        caminho = os.path.abspath(caminho)
        self._cwd = caminho
        prefixo = "(.venv) " if self._venv_ativo else ""
        prompt = f"{prefixo}PS {caminho}> "
        texto_atual = self.console.toPlainText()
        if texto_atual and not texto_atual.endswith("\n"):
            self._write_colored("\n", self._cor_texto)
        self._write_colored(prompt, self._cor_texto)
        self._mark_input_start()
        self._suprimindo_proximo_prompt = IS_WINDOWS


    @staticmethod
    def _extrair_prompt_terminal(text):
        linhas = []
        for linha in text.splitlines():
            limpa = re.sub(
                r"\x1b(?:\][^\x07]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~])",
                "",
                linha,
            ).strip()
            if limpa:
                linhas.append(limpa)
        if not linhas:
            return ""
        for linha in reversed(linhas):
            if PowerShellTerminalWidget._eh_prompt_powershell(linha):
                return linha
        return ""


    def append_output(self, text: str):
        """Escreve texto colorido de saída (usa cor do tema terminal)."""
        console = getattr(self, "console", None)
        if not _qobject_valido(self) or not _qobject_valido(console):
            return
        cor = _cor(self._tema, "terminal", "texto_brilhante", padrao="#ffffff")
        try:
            self._write_colored(text, cor)
            self._mark_input_start()
        except RuntimeError:
            # Saída atrasada pode chegar depois da destruição do widget Qt.
            return


    def clear_terminal(self):
        self.console.clear()
        self._resetar_saida_terminal()
        self._mark_input_start()


    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.console.setFocus)


