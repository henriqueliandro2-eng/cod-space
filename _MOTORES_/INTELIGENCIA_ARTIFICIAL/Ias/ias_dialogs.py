# 📁 _PAINEL_DIREITO_/Ias/ias_dialogs.py
"""
Diálogo de configurações da IA.
  Tab "IAs"           — gerenciador de provedores e papéis (tabela)
  Tab "System Prompt" — instrução adicional + max_tokens
  Tab "Perguntas"     — perguntas predefinidas
"""
import uuid
from typing import Optional
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QTextEdit, QPushButton,
    QFormLayout, QTabWidget, QWidget,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QListWidget, QListWidgetItem,
    QComboBox, QSpinBox,
    QScrollArea, QFrame,
)
from PySide6.QtCore import Qt
from .ias_Config import (
    carregar_provedores, salvar_provedores,
    carregar_perguntas, salvar_perguntas,
    PAPEIS_DISPONIVEIS,
    carregar_urls_modelos_custom, salvar_urls_modelos_custom,
)
from .ias_perguntas import PainelEditarPerguntas

# ── Plataformas externas pré-configuradas ────────────────────────────────────
# (nome_exibição, [urls_sugeridas], [modelos_sugeridos])
_PLATAFORMAS_EXTERNAS = [
    ("Personalizado...", [], []),
    ("OpenRouter", [
        "https://openrouter.ai/api/v1",
    ], [
        "openai/gpt-4o-mini",
        "openai/gpt-4o",
        "anthropic/claude-3-5-haiku",
        "anthropic/claude-3-5-sonnet",
        "google/gemini-flash-1.5",
        "google/gemini-2.0-flash-exp:free",
        "meta-llama/llama-3.1-8b-instruct:free",
        "meta-llama/llama-3.3-70b-instruct:free",
        "deepseek/deepseek-chat",
        "deepseek/deepseek-r1",
        "mistralai/mistral-small",
        "qwen/qwen-2.5-72b-instruct",
    ]),
    ("OpenAI", [
        "https://api.openai.com/v1",
    ], [
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4-turbo",
        "gpt-3.5-turbo",
        "o1-mini",
        "o1-preview",
    ]),
    ("Groq", [
        "https://api.groq.com/openai/v1",
    ], [
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
        "llama3-8b-8192",
        "llama3-70b-8192",
        "mixtral-8x7b-32768",
        "gemma2-9b-it",
        "gemma-7b-it",
    ]),
    ("Mistral AI", [
        "https://api.mistral.ai/v1",
    ], [
        "mistral-small-latest",
        "mistral-medium-latest",
        "mistral-large-latest",
        "codestral-latest",
        "open-mistral-7b",
        "open-mixtral-8x7b",
    ]),
    ("Together AI", [
        "https://api.together.xyz/v1",
    ], [
        "meta-llama/Llama-3-8b-chat-hf",
        "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "mistralai/Mixtral-8x7B-Instruct-v0.1",
        "Qwen/Qwen2.5-72B-Instruct-Turbo",
    ]),
    ("Anthropic", [
        "https://api.anthropic.com/v1",
    ], [
        "claude-3-5-haiku-20241022",
        "claude-3-5-sonnet-20241022",
        "claude-3-haiku-20240307",
        "claude-3-opus-20240229",
    ]),
    ("DeepSeek", [
        "https://api.deepseek.com/v1",
    ], [
        "deepseek-chat",
        "deepseek-coder",
        "deepseek-reasoner",
    ]),
    ("Ollama (remoto)", [
        "http://localhost:11434/v1",
    ], [
        "llama3.2",
        "llama3.1",
        "mistral",
        "qwen2.5-coder",
        "codellama",
        "phi4",
    ]),
]


# ── Módulos IA opcionais (nome_exibição, pip_name, descrição, uso_na_hen) ────
_MODULOS_IA_CONFIG = [
    (
        "Microfone (sounddevice)",
        "numpy==2.4.6 sounddevice==0.5.5",
        "Captura de áudio pelo microfone usando PortAudio.\n"
        "Inclui o NumPy, dependência direta do sounddevice.\n~25 MB.",
        "Ativa a gravação de voz no botão de microfone do painel da IA.",
    ),
    (
        "Transcrição de voz (Whisper)",
        "faster-whisper",
        "Transcrição local da voz para texto usando o Whisper em CPU.\n"
        "É uma dependência maior e baixa o modelo na primeira utilização.",
        "Converte a gravação do microfone em texto para enviar à IA.",
    ),
    (
        "sentence-transformers",
        "sentence-transformers",
        "Converte texto em vetores numéricos (embeddings) para busca semântica.\n"
        "Permite à IA encontrar contexto por similaridade de significado, não apenas\n"
        "por palavras-chave. Necessário para o índice de memória vetorial.\n~50 MB (pacote) + ~80 MB (modelo).",
        "Ativa a busca semântica no contexto de arquivos do projeto aberto.",
    ),
    (
        "faiss-cpu",
        "faiss-cpu",
        "Índice vetorial de alta performance desenvolvido pela Meta AI (FAISS).\n"
        "Armazena e pesquisa embeddings gerados pelo sentence-transformers de forma\n"
        "eficiente, mesmo em projetos com milhares de arquivos.\n~50 MB.",
        "Acelera a busca semântica — complemento do sentence-transformers.",
    ),
    (
        "torch (CPU)",
        "torch --index-url https://download.pytorch.org/whl/cpu",
        "PyTorch — motor de deep learning da Meta AI.\n"
        "Dependência indireta do sentence-transformers. Instale somente esta versão\n"
        "CPU se não tiver GPU NVIDIA. Se já tiver torch instalado, pule.\n~200 MB.",
        "Dependência do sentence-transformers (necessária apenas se não instalado ainda).",
    ),
]

class ConfigDialog(QDialog):
    def __init__(self, config: dict, parent=None, *, intelligence_host=None):
        super().__init__(parent)
        self._intelligence_host = (
            intelligence_host or getattr(parent, "_host", None)
        )
        self.setWindowTitle("⚙  Configurações da IA")
        self.setMinimumWidth(720)
        self.setMinimumHeight(480)
        self._config      = dict(config)
        self._dados_prov  = carregar_provedores()
        self._build()

    # ── Estrutura principal ───────────────────────────────────────────────────

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        tabs = QTabWidget()

        tab_ias = QWidget()
        self._build_tab_ias(tab_ias)
        tabs.addTab(tab_ias, "IAs")

        tab_sp = QWidget()
        self._build_tab_system_prompt(tab_sp)
        tabs.addTab(tab_sp, "System Prompt")

        tab_pq = QWidget()
        self._build_tab_perguntas(tab_pq)
        tabs.addTab(tab_pq, "Perguntas")

        tab_mod = QWidget()
        self._build_tab_modulos_ia(tab_mod)
        tabs.addTab(tab_mod, "Módulos IA")

        lay.addWidget(tabs, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("Salvar")
        btn_ok.setObjectName("btn_enviar")
        btn_ok.clicked.connect(self._salvar)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        lay.addLayout(btn_row)

    # ── Tab IAs ───────────────────────────────────────────────────────────────

    def _build_tab_ias(self, parent: QWidget):
        lay = QVBoxLayout(parent)
        lay.setSpacing(6)

        legenda = QLabel(
            "Clique nas células de papel para definir a prioridade (1° = principal, 2° = fallback...). "
            "Clique novamente para remover."
        )
        legenda.setWordWrap(True)
        legenda.setStyleSheet("color: #888; font-size: 11px;")
        lay.addWidget(legenda)

        n_papeis = len(PAPEIS_DISPONIVEIS)
        cols = ["Nome", "Tipo", "Modelo"] + [lbl for _, lbl in PAPEIS_DISPONIVEIS] + [""]
        self._tabela = QTableWidget(0, len(cols))
        self._tabela.setHorizontalHeaderLabels(cols)
        hh = self._tabela.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        for i in range(3, 3 + n_papeis):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(len(cols) - 1, QHeaderView.ResizeToContents)
        self._tabela.setSelectionMode(QTableWidget.NoSelection)
        self._tabela.verticalHeader().setVisible(False)
        self._tabela.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self._tabela, 1)

        btn_row = QHBoxLayout()
        btn_add_ext = QPushButton("+ IA Externa")
        btn_add_ext.setToolTip("OpenRouter, ChatGPT, Groq, Mistral...")
        btn_add_ext.clicked.connect(self._add_externa)
        btn_add_int = QPushButton("+ IA Interna (Ollama)")
        btn_add_int.setToolTip("Modelo rodando localmente via Ollama")
        btn_add_int.clicked.connect(self._add_interna)
        btn_row.addWidget(btn_add_ext)
        btn_row.addWidget(btn_add_int)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self._popular_tabela()

    def _popular_tabela(self):
        self._tabela.setRowCount(0)
        provedores = self._dados_prov.get("provedores", [])
        papeis     = self._dados_prov.get("papeis", {})

        for prov in provedores:
            row = self._tabela.rowCount()
            self._tabela.insertRow(row)
            pid = prov["id"]

            item_nome = QTableWidgetItem(prov.get("nome", ""))
            item_nome.setToolTip(prov.get("base_url", ""))
            self._tabela.setItem(row, 0, item_nome)

            tipo_txt = "Interna" if prov.get("tipo") == "interna" else "Externa"
            self._tabela.setItem(row, 1, QTableWidgetItem(tipo_txt))
            self._tabela.setItem(row, 2, QTableWidgetItem(prov.get("modelo", "")))

            for col_offset, (papel_key, _) in enumerate(PAPEIS_DISPONIVEIS):
                col = 3 + col_offset
                ordem = papeis.get(papel_key, [])
                prioridade = (ordem.index(pid) + 1) if pid in ordem else 0
                btn = self._criar_btn_prioridade(pid, papel_key, prioridade)
                self._tabela.setCellWidget(row, col, btn)

            acao_w = QWidget()
            acao_l = QHBoxLayout(acao_w)
            acao_l.setContentsMargins(2, 0, 2, 0)
            acao_l.setSpacing(2)
            btn_ed = QPushButton("✎")
            btn_ed.setFixedSize(22, 22)
            btn_ed.setToolTip("Editar")
            btn_ed.clicked.connect(lambda _, p=pid: self._editar_provedor(p))
            btn_rm = QPushButton("✕")
            btn_rm.setFixedSize(22, 22)
            btn_rm.setToolTip("Remover")
            btn_rm.clicked.connect(lambda _, p=pid: self._remover_provedor(p))
            acao_l.addWidget(btn_ed)
            acao_l.addWidget(btn_rm)
            self._tabela.setCellWidget(row, 3 + len(PAPEIS_DISPONIVEIS), acao_w)

    def _criar_btn_prioridade(self, pid: str, papel: str, prioridade: int) -> QPushButton:
        texto = f"{prioridade}°" if prioridade > 0 else "—"
        btn   = QPushButton(texto)
        btn.setFixedWidth(38)
        btn.setProperty("pid",   pid)
        btn.setProperty("papel", papel)
        btn.clicked.connect(lambda: self._ciclar_prioridade(btn))

        return btn

    def _ciclar_prioridade(self, btn: QPushButton):
        pid   = btn.property("pid")
        papel = btn.property("papel")
        lista: list = self._dados_prov.setdefault("papeis", {}).setdefault(papel, [])

        if pid in lista:
            lista.remove(pid)
            btn.setText("—")
        else:
            lista.append(pid)
            btn.setText(f"{lista.index(pid) + 1}°")

    def _add_externa(self):
        dlg = _DialogAdicionarIA("externa", self)
        if dlg.exec() == QDialog.Accepted:
            prov = dlg.get_provedor()
            prov["id"]   = str(uuid.uuid4())[:8]
            prov["tipo"] = "externa"
            self._dados_prov.setdefault("provedores", []).append(prov)
            self._popular_tabela()

    def _add_interna(self):
        dlg = _DialogAdicionarIA("interna", self)
        if dlg.exec() == QDialog.Accepted:
            prov = dlg.get_provedor()
            prov["id"]   = str(uuid.uuid4())[:8]
            prov["tipo"] = "interna"
            self._dados_prov.setdefault("provedores", []).append(prov)
            self._popular_tabela()

    def _editar_provedor(self, pid: str):
        prov = next(
            (p for p in self._dados_prov.get("provedores", []) if p["id"] == pid), None
        )
        if not prov:

            return

        dlg = _DialogAdicionarIA(prov.get("tipo", "externa"), self, prov)
        if dlg.exec() == QDialog.Accepted:
            prov.update(dlg.get_provedor())
            self._popular_tabela()

    def _remover_provedor(self, pid: str):
        self._dados_prov["provedores"] = [
            p for p in self._dados_prov.get("provedores", []) if p["id"] != pid
        ]
        for papel, _ in PAPEIS_DISPONIVEIS:
            lista = self._dados_prov.get("papeis", {}).get(papel, [])
            if pid in lista:
                lista.remove(pid)
        self._popular_tabela()

    # ── Tab System Prompt ─────────────────────────────────────────────────────

    def _build_tab_system_prompt(self, parent: QWidget):
        lay = QVBoxLayout(parent)
        lay.setSpacing(8)

        mt_row = QHBoxLayout()
        mt_lbl = QLabel("Max Tokens (por resposta):")
        mt_lbl.setToolTip(
            "Limite de tokens na resposta da IA.\n"
            "Diminua se sua API recusar por limite de plano.\n"
            "Aumente se as respostas ficarem cortadas."
        )
        self.sb_max_tokens = QSpinBox()
        self.sb_max_tokens.setRange(256, 65536)
        self.sb_max_tokens.setSingleStep(256)
        self.sb_max_tokens.setValue(int(self._config.get("max_tokens", 4096)))
        self.sb_max_tokens.setFixedWidth(100)
        mt_hint = QLabel("(padrão: 4096)")
        mt_hint.setStyleSheet("color: #888; font-size: 11px;")
        mt_row.addWidget(mt_lbl)
        mt_row.addWidget(self.sb_max_tokens)
        mt_row.addWidget(mt_hint)
        mt_row.addStretch()
        lay.addLayout(mt_row)

        lbl = QLabel("Instruções adicionais enviadas para a IA no início de cada conversa.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.te_system = QTextEdit()
        self.te_system.setPlainText(self._config.get("system_prompt", ""))
        lay.addWidget(self.te_system, 1)

    # ── Tab Perguntas pré-definidas ───────────────────────────────────────────

    def _build_tab_perguntas(self, parent: QWidget):
        lay = QVBoxLayout(parent)
        lay.setContentsMargins(0, 0, 0, 0)
        self._editor_perguntas = PainelEditarPerguntas(
            carregar_perguntas()
        )
        lay.addWidget(self._editor_perguntas, 1)

    # ── Tab Módulos IA ────────────────────────────────────────────────────────

    def _build_tab_modulos_ia(self, parent: QWidget):
        outer = QVBoxLayout(parent)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)

        intro = QLabel(
            "Módulos opcionais que ampliam as capacidades da IA na hen IDE.\n"
            "São instalados na <b>_venv_hen_</b> — ambiente separado da IDE e do projeto do usuário."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #aaa; font-size: 11px;")
        outer.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        for nome, pip_name, descricao, uso in _MODULOS_IA_CONFIG:
            card = QFrame()
            card.setFrameShape(QFrame.StyledPanel)
            card_lay = QVBoxLayout(card)
            card_lay.setSpacing(4)

            lbl_nome = QLabel(f"<b>{nome}</b>")
            lbl_pip  = QLabel(f"<code>pip install {pip_name}</code>")
            lbl_pip.setStyleSheet("color: #888; font-size: 11px;")
            lbl_desc = QLabel(descricao)
            lbl_desc.setWordWrap(True)
            lbl_desc.setStyleSheet("color: #bbb; font-size: 11px;")
            lbl_uso  = QLabel(f"<i>Na hen:</i> {uso}")
            lbl_uso.setWordWrap(True)
            lbl_uso.setStyleSheet("color: #7ec; font-size: 11px;")

            btn = QPushButton(f"🐍 Instalar na _venv_hen_")
            btn.setToolTip(f"Abre o painel _venv_hen_ para instalar: {pip_name}")
            btn.clicked.connect(lambda _, p=pip_name: self._instalar_modulo_ia(p))

            card_lay.addWidget(lbl_nome)
            card_lay.addWidget(lbl_pip)
            card_lay.addWidget(lbl_desc)
            card_lay.addWidget(lbl_uso)
            card_lay.addWidget(btn)
            lay.addWidget(card)

        lay.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll, 1)
        self._modulos_lay = lay
        self._reconstruir_modulos_ia()

    def _reconstruir_modulos_ia(self):
        """Exibe somente módulos cujas dependências ainda não estão instaladas."""
        from COMPARTILHADO_.APPDATA import appdata

        while self._modulos_lay.count():
            item = self._modulos_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        instalados = appdata.pacotes_venv_instalados()
        disponiveis = [
            modulo
            for modulo in _MODULOS_IA_CONFIG
            if not appdata.comando_venv_instalado(modulo[1], instalados)
        ]

        if not disponiveis:
            concluido = QLabel(
                "Todos os módulos opcionais da IA já estão instalados na "
                "<b>_venv_hen_</b>."
            )
            concluido.setWordWrap(True)
            concluido.setStyleSheet("color: #4ec994; font-size: 11px;")
            self._modulos_lay.addWidget(concluido)
        else:
            for nome, pip_name, descricao, uso in disponiveis:
                card = QFrame()
                card.setFrameShape(QFrame.StyledPanel)
                card_lay = QVBoxLayout(card)
                card_lay.setSpacing(4)

                lbl_nome = QLabel(f"<b>{nome}</b>")
                lbl_pip = QLabel(f"<code>pip install {pip_name}</code>")
                lbl_pip.setStyleSheet("color: #888; font-size: 11px;")
                lbl_desc = QLabel(descricao)
                lbl_desc.setWordWrap(True)
                lbl_desc.setStyleSheet("color: #bbb; font-size: 11px;")
                lbl_uso = QLabel(f"<i>Na hen:</i> {uso}")
                lbl_uso.setWordWrap(True)
                lbl_uso.setStyleSheet("color: #7ec; font-size: 11px;")

                btn = QPushButton("🐍 Instalar na _venv_hen_")
                btn.setToolTip(
                    f"Abre o painel _venv_hen_ para instalar: {pip_name}"
                )
                btn.clicked.connect(
                    lambda _, p=pip_name: self._instalar_modulo_ia(p)
                )

                card_lay.addWidget(lbl_nome)
                card_lay.addWidget(lbl_pip)
                card_lay.addWidget(lbl_desc)
                card_lay.addWidget(lbl_uso)
                card_lay.addWidget(btn)
                self._modulos_lay.addWidget(card)

        self._modulos_lay.addStretch()

    def _instalar_modulo_ia(self, pip_name: str):
        """Abre a venv e inicia a instalação do módulo selecionado."""
        self._abrir_venv_hen(pip_name)

    # ── Salvar ────────────────────────────────────────────────────────────────

    def _salvar(self):
        self._config["system_prompt"] = self.te_system.toPlainText().strip()
        self._config["max_tokens"]    = self.sb_max_tokens.value()
        perguntas = self._editor_perguntas.get_perguntas()
        self._config["perguntas_predefinidas"] = perguntas
        salvar_perguntas(perguntas)
        salvar_provedores(self._dados_prov)
        self.accept()


    def _criar_card_modulo(self, nome: str, pip_name: str, descricao: str, uso: str) -> QWidget:
        from PySide6.QtWidgets import QWidget as _W, QVBoxLayout as _VL, QHBoxLayout as _HL, QLabel as _Lbl, QPushButton as _Btn
        card = _W()
        card.setStyleSheet(
            "QWidget { background: #0d1a0d; border: 1px solid #1a3a1a; border-radius: 6px; }"
        )
        lay = _VL(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)

        cab = _HL()
        lbl_nome = _Lbl(f"<b>{nome}</b>")
        lbl_nome.setStyleSheet("color: #4ec994; font-size: 12px; background: transparent; border: none;")
        pip_badge = _Lbl(f"<code style=\'color:#555; font-size:10px\'>pip install {pip_name}</code>")
        pip_badge.setStyleSheet("background: transparent; border: none;")
        btn_instalar = _Btn("🐍  Instalar na _venv_hen_")
        btn_instalar.setFixedHeight(26)
        btn_instalar.setStyleSheet(
            "QPushButton { background: #1a3a1a; color: #4ec994; "
            "border: 1px solid #2a5a2a; border-radius: 4px; "
            "font-size: 10px; padding: 0 10px; }"
            "QPushButton:hover { background: #2a4a2a; }"
        )
        btn_instalar.setToolTip(f"Abre a _venv_hen_ para instalar:\npip install {pip_name}")
        btn_instalar.clicked.connect(self._abrir_venv_hen)
        cab.addWidget(lbl_nome)
        cab.addWidget(pip_badge)
        cab.addStretch()
        cab.addWidget(btn_instalar)
        lay.addLayout(cab)

        lbl_desc = _Lbl(descricao)
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #888; font-size: 10px; background: transparent; border: none;")
        lay.addWidget(lbl_desc)

        lbl_uso = _Lbl(f"<span style=\'color:#e6c547\'>\u25b8 {uso}</span>")
        lbl_uso.setWordWrap(True)
        lbl_uso.setStyleSheet("font-size: 10px; background: transparent; border: none;")
        lay.addWidget(lbl_uso)

        return card

    def _abrir_venv_hen(self, pip_name: str | None = None):
        """Solicita ao host a abertura da venv compartilhada, se disponível."""
        from PySide6.QtWidgets import QMessageBox
        from _NUCLEO_.contratos import CapabilityUnavailable

        host = self._intelligence_host
        resultado = (
            host.open_shared_venv(pip_name)
            if host is not None
            else CapabilityUnavailable(
                "open_shared_venv", "O host da aplicação não foi conectado."
            )
        )
        if isinstance(resultado, CapabilityUnavailable):
            QMessageBox.information(self, "Venv indisponível", resultado.message)

    def get_config(self) -> dict:
        return self._config

# ── Diálogo de adicionar / editar provedor ────────────────────────────────────

class _DialogAdicionarIA(QDialog):
    def __init__(self, tipo: str, parent=None, dados: Optional[dict] = None):
        super().__init__(parent)
        self._tipo   = tipo
        self._dados  = dados or {}
        self._custom = carregar_urls_modelos_custom()   # { plataforma: {urls:[],modelos:[]} }
        titulo = "IA Interna (Ollama)" if tipo == "interna" else "IA Externa"
        self.setWindowTitle(f"{'Editar' if dados else 'Adicionar'} {titulo}")
        self.setMinimumWidth(500)
        self._build()
        if dados:
            self._carregar(dados)
        elif self._tipo == "externa":
            self._ao_mudar_plataforma(0)

    # ⚠️  função grande (68 linhas)
    def _build(self):
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        # ── Nome ──────────────────────────────────────────────────────────────
        self.le_nome = QLineEdit()
        if self._tipo == "interna":
            self.le_nome.setPlaceholderText("Ex: Ollama — Llama 3")
        else:
            self.le_nome.setPlaceholderText("Ex: Minha IA, Groq Pessoal...")
        form.addRow("Nome:", self.le_nome)

        if self._tipo == "externa":
            # ── 1° Seleção: Plataforma ────────────────────────────────────────
            self.cb_plataforma = QComboBox()
            for nome_plat, _, _ in _PLATAFORMAS_EXTERNAS:
                self.cb_plataforma.addItem(nome_plat)
            self.cb_plataforma.currentIndexChanged.connect(self._ao_mudar_plataforma)
            form.addRow("Plataforma:", self.cb_plataforma)

            # ── 2° Seleção: URL da API ────────────────────────────────────────
            _estilo_combo = (
                "QComboBox::drop-down {"
                "  width: 22px;"
                "  background-color: #7b1fa2;"
                "  border-left: 1px solid #ce93d8;"
                "  border-radius: 0 3px 3px 0;"
                "}"
                "QComboBox::down-arrow {"
                "  border-left:  5px solid transparent;"
                "  border-right: 5px solid transparent;"
                "  border-top:   6px solid #f48fb1;"
                "  width: 0; height: 0;"
                "}"
            )
            self.cb_url = QComboBox()
            self.cb_url.setEditable(True)
            self.cb_url.setInsertPolicy(QComboBox.NoInsert)
            self.cb_url.lineEdit().setPlaceholderText("https://...")
            self.cb_url.setStyleSheet(_estilo_combo)
            form.addRow("URL da API:", self.cb_url)

            # ── 3° Seleção: Modelo ────────────────────────────────────────────
            self.cb_modelo = QComboBox()
            self.cb_modelo.setEditable(True)
            self.cb_modelo.setInsertPolicy(QComboBox.NoInsert)
            self.cb_modelo.lineEdit().setPlaceholderText("nome-do-modelo")
            self.cb_modelo.setStyleSheet(_estilo_combo)
            form.addRow("Modelo:", self.cb_modelo)

            # ── Chave API ─────────────────────────────────────────────────────
            self.le_chave = QLineEdit()
            self.le_chave.setPlaceholderText("sk-...")
            self.le_chave.setEchoMode(QLineEdit.Password)
            form.addRow("Chave API:", self.le_chave)

        else:
            # ── Interna (Ollama) ──────────────────────────────────────────────
            self.le_url = QLineEdit()
            self.le_url.setPlaceholderText("http://localhost:11434")
            form.addRow("URL Ollama:", self.le_url)

            btn_detectar = QPushButton("🔍 Detectar modelos instalados")
            btn_detectar.clicked.connect(self._detectar_ollama)
            form.addRow("", btn_detectar)

            self.le_modelo = QLineEdit()
            self.le_modelo.setPlaceholderText("llama3:8b")
            form.addRow("Modelo:", self.le_modelo)

        lay.addLayout(form)
        lay.addSpacing(8)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("OK")
        btn_ok.setObjectName("btn_enviar")
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        lay.addLayout(btn_row)

    def _urls_completas(self, nome_plat: str, urls_preset: list) -> list:
        """Preset + customizados salvos pelo usuário, sem duplicatas."""
        custom = self._custom.get(nome_plat, {}).get("urls", [])
        vistos = set()
        resultado = []
        for u in urls_preset + custom:
            if u not in vistos:
                vistos.add(u)
                resultado.append(u)
        return resultado

    def _modelos_completos(self, nome_plat: str, modelos_preset: list) -> list:
        """Preset + customizados salvos pelo usuário, sem duplicatas."""
        custom = self._custom.get(nome_plat, {}).get("modelos", [])
        vistos = set()
        resultado = []
        for m in modelos_preset + custom:
            if m not in vistos:
                vistos.add(m)
                resultado.append(m)
        return resultado

    def _ao_mudar_plataforma(self, idx: int):
        """Atualiza URL e modelos conforme a plataforma selecionada."""
        if idx < 0 or idx >= len(_PLATAFORMAS_EXTERNAS):

            return

        nome_plat, urls_preset, modelos_preset = _PLATAFORMAS_EXTERNAS[idx]
        urls    = self._urls_completas(nome_plat, urls_preset)
        modelos = self._modelos_completos(nome_plat, modelos_preset)

        # Atualiza URLs
        self.cb_url.blockSignals(True)
        texto_url_atual = self.cb_url.currentText()
        self.cb_url.setCompleter(None)
        self.cb_url.clear()
        for u in urls:
            self.cb_url.addItem(u)
        if texto_url_atual and texto_url_atual not in urls:
            self.cb_url.addItem(texto_url_atual)
            self.cb_url.setCurrentText(texto_url_atual)
        elif urls:
            self.cb_url.setCurrentIndex(0)
        self.cb_url.blockSignals(False)

        # Atualiza modelos
        self.cb_modelo.blockSignals(True)
        texto_modelo_atual = self.cb_modelo.currentText()
        self.cb_modelo.setCompleter(None)
        self.cb_modelo.clear()
        for m in modelos:
            self.cb_modelo.addItem(m)
        if texto_modelo_atual and texto_modelo_atual not in modelos:
            self.cb_modelo.addItem(texto_modelo_atual)
            self.cb_modelo.setCurrentText(texto_modelo_atual)
        elif modelos:
            self.cb_modelo.setCurrentIndex(0)
        self.cb_modelo.blockSignals(False)

        # Auto-preenche nome se ainda estiver em branco
        if not self.le_nome.text().strip() and nome_plat != "Personalizado...":
            self.le_nome.setText(nome_plat)

    # ⚠️  função grande (51 linhas)
    def _carregar(self, dados: dict):
        """Preenche o formulário ao editar um provedor existente."""
        self.le_nome.setText(dados.get("nome", ""))
        url    = dados.get("base_url", "")
        modelo = dados.get("modelo", "")

        if self._tipo == "externa":
            # Tenta detectar a plataforma pelo URL (exato ou substring sem protocolo)
            _ultimo   = len(_PLATAFORMAS_EXTERNAS) - 1
            found_idx = _ultimo
            url_norm  = url.rstrip("/").split("://")[-1]
            for i, (_, urls, _) in enumerate(_PLATAFORMAS_EXTERNAS[:-1]):
                for u in urls:
                    u_norm = u.rstrip("/").split("://")[-1]
                    if url_norm == u_norm or url_norm in u_norm or u_norm in url_norm:
                        found_idx = i
                        break
                if found_idx != _ultimo:
                    break

            # Bloqueia sinal para não auto-preencher nome com o preset
            self.cb_plataforma.blockSignals(True)
            self.cb_plataforma.setCurrentIndex(found_idx)
            self.cb_plataforma.blockSignals(False)

            # Popula URLs e modelos do preset manualmente
            _, urls_preset, modelos_preset = _PLATAFORMAS_EXTERNAS[found_idx]

            nome_plat = _PLATAFORMAS_EXTERNAS[found_idx][0]
            urls_merged    = self._urls_completas(nome_plat, urls_preset)
            modelos_merged = self._modelos_completos(nome_plat, modelos_preset)

            self.cb_url.blockSignals(True)
            self.cb_url.clear()
            for u in urls_merged:
                self.cb_url.addItem(u)
            if url and url not in urls_merged:
                self.cb_url.addItem(url)
            self.cb_url.setCurrentText(url)
            self.cb_url.blockSignals(False)

            self.cb_modelo.blockSignals(True)
            self.cb_modelo.clear()
            for m in modelos_merged:
                self.cb_modelo.addItem(m)
            if modelo and modelo not in modelos_merged:
                self.cb_modelo.addItem(modelo)
            self.cb_modelo.setCurrentText(modelo)
            self.cb_modelo.blockSignals(False)

            if hasattr(self, "le_chave"):
                self.le_chave.setText(dados.get("chave", ""))
        else:
            self.le_url.setText(url)
            self.le_modelo.setText(modelo)

    def _detectar_ollama(self):
        import requests as _req
        url = (self.le_url.text().strip() or "http://localhost:11434").rstrip("/")
        try:
            r = _req.get(f"{url}/api/tags", timeout=5)
            r.raise_for_status()
            modelos = [m["name"] for m in r.json().get("models", [])]
            if modelos:
                self.le_modelo.setText(modelos[0])
                from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup
                lista = "<br>".join(f"&nbsp;&nbsp;• {m}" for m in modelos)
                HenPopup.info(
                    "Modelos detectados",
                    f"Modelos encontrados:<br>{lista}",
                    informativo=f"Selecionado: {modelos[0]} — edite o campo 'Modelo' para escolher outro.",
                    parent=self,
                )
            else:
                from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup
                HenPopup.aviso(
                    "Sem modelos",
                    "Ollama respondeu mas não há modelos instalados.",
                    informativo="Use <code>ollama pull &lt;modelo&gt;</code> no terminal para instalar um.",
                    parent=self,
                )
        except Exception as e:
            from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup
            HenPopup.erro(
                "Ollama não encontrado",
                f"Não foi possível conectar ao Ollama em:<br><code>{url}</code>",
                informativo=f"Erro: {e}",
                parent=self,
            )

    def accept(self):
        """Salva valores customizados no AppData antes de fechar."""
        if self._tipo == "externa":
            idx       = self.cb_plataforma.currentIndex()
            nome_plat = _PLATAFORMAS_EXTERNAS[idx][0] if 0 <= idx < len(_PLATAFORMAS_EXTERNAS) else "Personalizado..."
            _, urls_preset, modelos_preset = _PLATAFORMAS_EXTERNAS[idx] if 0 <= idx < len(_PLATAFORMAS_EXTERNAS) else ("", [], [])

            url    = self.cb_url.currentText().strip()
            modelo = self.cb_modelo.currentText().strip()

            bloco = self._custom.setdefault(nome_plat, {"urls": [], "modelos": []})

            if url and url not in urls_preset and url not in bloco["urls"]:
                bloco["urls"].append(url)

            if modelo and modelo not in modelos_preset and modelo not in bloco["modelos"]:
                bloco["modelos"].append(modelo)

            salvar_urls_modelos_custom(self._custom)

        super().accept()

    def get_provedor(self) -> dict:
        if self._tipo == "externa":
            url    = self.cb_url.currentText().strip()
            modelo = self.cb_modelo.currentText().strip()
            chave  = self.le_chave.text().strip() if hasattr(self, "le_chave") else ""
        else:
            url    = self.le_url.text().strip()
            modelo = self.le_modelo.text().strip()
            chave  = ""

        return {
            "nome":     self.le_nome.text().strip(),
            "base_url": url,
            "modelo":   modelo,
            "chave":    chave,
        }
