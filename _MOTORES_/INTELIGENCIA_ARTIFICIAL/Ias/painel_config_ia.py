# 📁 _PAINEL_DIREITO_/Ias/painel_config_ia.py
"""
Painel de configurações da IA embutido como aba no terminal inferior.
Substitui o popup ConfigDialog quando o terminal_tabs estiver disponível.
"""
import uuid
from typing import Optional
from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QTextEdit, QPushButton,
    QFormLayout, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QSpinBox, QDialog,
)
from COMPARTILHADO_.ajuda import criar_botao_ajuda
from .ias_perguntas import PainelEditarPerguntas
from .ias_Config import (
    carregar_provedores, salvar_provedores,
    carregar_perguntas, salvar_perguntas,
    PAPEIS_DISPONIVEIS,
)
from .ias_dialogs import _DialogAdicionarIA, _MODULOS_IA_CONFIG

class PainelConfigIA(QWidget):
    """Versão embutível do ConfigDialog — abre como aba no painel inferior."""

    salvo = Signal()

    def __init__(self, painel_ia, parent=None):
        super().__init__(parent)
        self._painel_ia  = painel_ia
        self._config     = dict(painel_ia.config)
        self._dados_prov = carregar_provedores()
        self._build()

    # ── Atualização quando a aba já está aberta ───────────────────────────────

    def atualizar(self, painel_ia):
        self._painel_ia  = painel_ia
        self._config     = dict(painel_ia.config)
        self._dados_prov = carregar_provedores()
        self._popular_tabela()
        self.atualizar_modulos()
        self.te_system.setPlainText(self._config.get("system_prompt", ""))
        self.sb_max_tokens.setValue(int(self._config.get("max_tokens", 4096)))
        self._editor_perguntas.set_perguntas(carregar_perguntas())

    # ── Construção do layout ──────────────────────────────────────────────────

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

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
        btn_ajuda = criar_botao_ajuda(
            "<b>Configurações da IA</b><br>"
            "Configure os provedores, modelos e perguntas rápidas do chat.",
            titulo="Como usar as Configurações da IA",
            tooltip="Como usar as Configurações da IA",
            parent=self,
        )
        btn_row.addWidget(btn_ajuda)
        btn_row.addStretch()
        btn_cancel = QPushButton("Descartar")
        btn_cancel.setToolTip("Fecha a aba sem salvar")
        btn_cancel.clicked.connect(self._fechar_aba)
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
            "Clique nas células de papel para definir a prioridade "
            "(1° = principal, 2° = fallback...). Clique novamente para remover."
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
                marcado = pid in papeis.get(papel_key, [])
                btn = self._criar_btn_prioridade(
                    pid,
                    papel_key,
                    row + 1 if marcado else 0,
                )
                self._tabela.setCellWidget(row, col, btn)

            from PySide6.QtWidgets import QHBoxLayout as _HL
            acao_w = QWidget()
            acao_l = _HL(acao_w)
            acao_l.setContentsMargins(2, 0, 2, 0)
            acao_l.setSpacing(2)
            btn_ed = QPushButton("✎ Editar")
            btn_ed.setToolTip("Editar este provedor")
            btn_ed.clicked.connect(lambda _, p=pid: self._editar_provedor(p))
            btn_rm = QPushButton("✕ Remover")
            btn_rm.setToolTip("Remover este provedor")
            btn_rm.clicked.connect(lambda _, p=pid: self._remover_provedor(p))
            acao_l.addWidget(btn_ed)
            acao_l.addWidget(btn_rm)
            self._tabela.setCellWidget(row, 3 + len(PAPEIS_DISPONIVEIS), acao_w)
        self._reordenar_papeis_por_linha()
        self._recalcular_numeros_papeis()

    def _criar_btn_prioridade(
        self,
        pid: str,
        papel: str,
        prioridade: int,
    ) -> QPushButton:
        texto = f"{prioridade}°" if prioridade > 0 else "—"
        btn   = QPushButton(texto)
        btn.setFixedWidth(38)
        btn.setProperty("pid",   pid)
        btn.setProperty("papel", papel)
        btn.setProperty("linha", prioridade if prioridade > 0 else 0)
        btn.clicked.connect(lambda: self._ciclar_prioridade(btn))

        return btn

    def _ciclar_prioridade(self, btn: QPushButton):
        pid = btn.property("pid")
        papel = btn.property("papel")
        linha = self._linha_do_botao(btn)
        if linha is None:
            return
        lista: list = self._dados_prov.setdefault("papeis", {}).setdefault(papel, [])
        if pid in lista:
            lista.remove(pid)
            btn.setText("—")
            btn.setProperty("linha", 0)
        else:
            lista.append(pid)
            btn.setText(f"{linha}°")
            btn.setProperty("linha", linha)
        self._reordenar_papeis_por_linha()
        self._recalcular_numeros_papeis()

    def _linha_do_botao(self, btn: QPushButton) -> int | None:
        for row in range(self._tabela.rowCount()):
            for col in range(3, 3 + len(PAPEIS_DISPONIVEIS)):
                if self._tabela.cellWidget(row, col) is btn:
                    return row + 1
        return None

    def _reordenar_papeis_por_linha(self) -> None:
        """Mantém a cadeia de fallback na ordem atual das linhas."""
        provedores = self._dados_prov.get("provedores", [])
        posicao = {
            str(provedor.get("id")): indice
            for indice, provedor in enumerate(provedores)
        }
        papeis = self._dados_prov.setdefault("papeis", {})
        for papel, _ in PAPEIS_DISPONIVEIS:
            lista = papeis.setdefault(papel, [])
            papeis[papel] = sorted(
                [pid for pid in lista if str(pid) in posicao],
                key=lambda pid: posicao[str(pid)],
            )

    def _recalcular_numeros_papeis(self) -> None:
        """Atualiza todas as células para row_index + 1."""
        provedores = self._dados_prov.get("provedores", [])
        papeis = self._dados_prov.get("papeis", {})
        for row, prov in enumerate(provedores):
            pid = prov.get("id")
            for col_offset, (papel, _) in enumerate(PAPEIS_DISPONIVEIS):
                col = 3 + col_offset
                btn = self._tabela.cellWidget(row, col)
                if not isinstance(btn, QPushButton):
                    continue
                marcado = pid in papeis.get(papel, [])
                btn.setText(f"{row + 1}°" if marcado else "—")
                btn.setProperty("linha", row + 1 if marcado else 0)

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
        self._reordenar_papeis_por_linha()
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

    # ── Tab Perguntas ─────────────────────────────────────────────────────────

    def _build_tab_perguntas(self, parent: QWidget):
        lay = QVBoxLayout(parent)
        lay.setContentsMargins(0, 0, 0, 0)
        self._editor_perguntas = PainelEditarPerguntas(
            carregar_perguntas()
        )
        lay.addWidget(self._editor_perguntas, 1)

    # ── Tab Módulos IA ────────────────────────────────────────────────────────

    def _build_tab_modulos_ia(self, parent: QWidget):
        from PySide6.QtWidgets import QScrollArea
        outer = QVBoxLayout(parent)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)

        intro = QLabel(
            "Módulos opcionais que ampliam as capacidades da IA no hen-ia.\n"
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

            btn = QPushButton("🐍 Instalar na _venv_hen_")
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

    def atualizar_modulos(self):
        """Recalcula os módulos disponíveis após uma alteração na venv."""
        if hasattr(self, "_modulos_lay"):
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

    # ── Salvar / Fechar ───────────────────────────────────────────────────────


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
        """Solicita a venv compartilhada ao host do núcleo."""
        from PySide6.QtWidgets import QMessageBox
        from _NUCLEO_.contratos import CapabilityUnavailable

        host = getattr(self._painel_ia, "_host", None)
        resultado = (
            host.open_shared_venv(pip_name)
            if host is not None
            else CapabilityUnavailable(
                "open_shared_venv", "O host da aplicação não foi conectado."
            )
        )
        if isinstance(resultado, CapabilityUnavailable):
            QMessageBox.information(self, "Venv indisponível", resultado.message)

    def _salvar(self):
        self._config["system_prompt"] = self.te_system.toPlainText().strip()
        self._config["max_tokens"]    = self.sb_max_tokens.value()
        perguntas = self._editor_perguntas.get_perguntas()
        self._config["perguntas_predefinidas"] = perguntas
        salvar_perguntas(perguntas)

        self._reordenar_papeis_por_linha()
        self._recalcular_numeros_papeis()
        salvar_provedores(self._dados_prov)

        from .ias_Config import salvar_config
        salvar_config(self._config)

        painel = self._painel_ia
        painel.config = dict(self._config)
        painel._chat.set_perguntas(self._config.get("perguntas_predefinidas", []))
        painel.historico_chat = [m for m in painel.historico_chat if m["role"] != "system"]
        if painel.historico_chat:
            painel._montar_system_prompt()
        painel._chat.append_mensagem("sistema", "✅ Configurações salvas.")

        self.salvo.emit()

    def _fechar_aba(self):
        pai = self.parentWidget()
        while pai is not None:
            if isinstance(pai, QTabWidget):
                indice = pai.indexOf(self)
                if indice >= 0:
                    pai.removeTab(indice)
                    self.deleteLater()
                    return
            pai = pai.parentWidget()
        self.close()
