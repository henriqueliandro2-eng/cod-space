# 📁 _MOTORES_/Git/git_ui.py
"""
📁 _MOTORES_/Git/git_ui.py
Orquestrador do painel GitHub.

Mantém o GitTerminal vivo durante toda a sessão e troca entre as 3 telas:
    Tela 1 — GitUIEntrar    (não logado)
    Tela 2 — GitUIConta     (logado, sem projeto)
    Tela 3 — GitUIProjeto   (projeto aberto)

O App_.py importa apenas PainelGitHub — nada muda lá fora.
"""

from PySide6.QtCore    import Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QStackedWidget
from pathlib import Path
from .git_config        import config_github
from .a__git_ui_entrar  import GitTerminal, GitUIEntrar
from .b__git_ui_conta   import GitUIConta
from .c__git_ui_projeto._projeto import GitUIProjeto
from shiboken6 import isValid as _cpp_is_valid
from _NUCLEO_.contratos import GitHost
from LOG_.log    import log
from CONFIGURA_.gerenciador_tema import tema_global
_ARQ = "git_ui.py"


def _qobject_valido(objeto) -> bool:
    if objeto is None:
        return False
    try:
        return bool(_cpp_is_valid(objeto))
    except (RuntimeError, TypeError):
        return False


# Índices das telas no QStackedWidget
_TELA_ENTRAR  = 0
_TELA_CONTA   = 1
_TELA_PROJETO = 2

class PainelGitHub(QWidget):
    """
    Widget principal do Git — exposto ao App_.py.

    Sinais:
        projeto_baixado(str)  — caminho local do projeto criado/baixado
    """

    projeto_baixado          = Signal(str)
    criar_projeto_solicitado = Signal()
    commit_realizado         = Signal()
    push_realizado           = Signal()

    def __init__(
        self,
        tema: dict = None,
        parent=None,
        *,
        host: GitHost | None = None,
    ):
        super().__init__(parent)
        self._tema = tema or tema_global().dados()
        self._host = host
        self._projeto_atual: str | None = None
        self._construir()
        self._aplicar_tema()

    # ── Construção ────────────────────────────────────────────────────

    def _construir(self):
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        self._terminal = GitTerminal()
        self._pilha    = QStackedWidget()

        self._tela_entrar  = GitUIEntrar(self._terminal)
        self._tela_conta   = GitUIConta(self._terminal)
        self._tela_projeto = self._criar_tela_projeto()

        self._tela_entrar.set_callback_autenticado(self._ao_autenticado)

        self._tela_conta.set_callback_projeto_aberto(self._ir_para_projeto)
        self._tela_conta.set_callback_abrir_projeto_atual(
            self._abrir_projeto_atual
        )
        self._tela_conta.set_callback_sair(self._ir_para_entrar)
        self._tela_conta.set_callback_criar_projeto(self._ao_criar_projeto)
        self._tela_conta.set_callback_adicionar_conta(self._ao_adicionar_conta)
        self._tela_conta.set_callback_conta_trocada(self._ao_conta_trocada)

        self._pilha.addWidget(self._tela_entrar)
        self._pilha.addWidget(self._tela_conta)
        self._pilha.addWidget(self._tela_projeto)

        raiz.addWidget(self._pilha, 1)
        raiz.addWidget(self._terminal)

        if config_github().esta_logado():
            cfg  = config_github()
            nome = cfg.nome or cfg.login or ""
            self._terminal.ja_logado(nome)
            self._pilha.setCurrentIndex(_TELA_CONTA)
            self._tela_conta.atualizar_usuario()
            log.info(_ARQ, "_construir", "sessão ativa — exibindo tela de conta")
        else:
            self._terminal.sistema_iniciado()
            self._pilha.setCurrentIndex(_TELA_ENTRAR)

    def _criar_tela_projeto(self):
        tela = GitUIProjeto(self._terminal, host=self._host)
        tela.set_callback_fechar_projeto(self._ir_para_conta)
        tela.set_callback_sair(self._ir_para_entrar)
        tela.set_callback_abrir_conta_token(self.abrir_conta_token)
        tela.set_callback_conta_trocada(self._ao_conta_trocada)
        tela.set_callback_recriar_tela(self._recriar_tela_projeto)
        tela.commit_realizado.connect(self.commit_realizado)
        tela.push_realizado.connect(self._ao_push_realizado)
        tela.atualizacao_realizada.connect(self._ao_atualizacao_realizada)
        tela.atualizar_tema(tema_global())
        return tela

    def _recriar_tela_projeto(self):
        """Reconstrói a tela quando a aba Git destruiu seus widgets filhos."""
        antiga = getattr(self, "_tela_projeto", None)
        antiga_valida = _qobject_valido(antiga)
        indice = self._pilha.indexOf(antiga) if antiga_valida else _TELA_PROJETO
        indice = max(0, min(indice, self._pilha.count()))
        era_atual = antiga_valida and self._pilha.currentWidget() is antiga
        caminho = self._projeto_valido(
            getattr(antiga, "_caminho", None) if antiga_valida else None
        ) or self._projeto_valido()

        nova = self._criar_tela_projeto()
        self._pilha.insertWidget(indice, nova)
        self._tela_projeto = nova
        if antiga_valida:
            self._pilha.removeWidget(antiga)
            antiga.deleteLater()
        if caminho:
            nova.abrir_projeto(caminho)
        if era_atual:
            self._pilha.setCurrentWidget(nova)
        return nova

    # ── Tema ──────────────────────────────────────────────────────────

    # 💡 fallback_opc = Literal["#888888"] ← defina os valores válidos
    def _c(self, chave: str, fallback: str = "#888888") -> str:
        interface_por_chave = {
            "fundo": "interface.fundo_painel",
            "texto": "interface.texto",
            "borda": "interface.borda",
            "item_hover": "interface.fundo_item_hover",
            "item_selecionado": "interface.fundo_item_selecionado",
            "botao_fundo": "interface.botao_padrao_fundo",
            "botao_hover": "interface.fundo_item_hover",
            "botao_texto": "interface.botao_padrao_texto",
            "botao_commit_fundo": "interface.botao_run_fundo",
            "botao_commit_hover": "interface.botao_run_hover",
            "botao_commit_texto": "interface.botao_run_texto",
            "input_fundo": "interface.inputs",
            "input_texto": "interface.texto",
            "input_placeholder": "interface.texto_fraco",
            "cor_branch": "interface.texto_destaque",
        }
        tema = tema_global()
        chave_interface = interface_por_chave.get(chave)
        if chave_interface:
            fallback = tema.cor(chave_interface, fallback)
        return tema.cor(f"painel_git.{chave}", fallback)

    # ⚠️  função grande (74 linhas)
    def _aplicar_tema(self):
        fundo        = self._c("fundo",              "#0a0a0a")
        texto        = self._c("texto",              "#e0e0e0")
        borda        = self._c("borda",              "#1a1a1a")
        hover        = self._c("item_hover",         "#1a1a2e")
        selecionado  = self._c("item_selecionado",   "#264f78")
        btn_fundo    = self._c("botao_fundo",        "#1e3a5f")
        btn_hover    = self._c("botao_hover",        "#264f78")
        btn_texto    = self._c("botao_texto",        "#e0e0e0")
        commit_fundo = self._c("botao_commit_fundo", "#4CAF50")
        commit_hover = self._c("botao_commit_hover", "#45a049")
        commit_texto = self._c("botao_commit_texto", "#ffffff")
        input_fundo  = self._c("input_fundo",        "#1a1a1a")
        input_texto  = self._c("input_texto",        "#e0e0e0")
        input_ph     = self._c("input_placeholder",  "#555555")
        cor_branch   = self._c("cor_branch",         "#c678dd")

        self.setStyleSheet(f"""
            QWidget {{
                background-color: {fundo};
                color: {texto};
                font-family: 'Segoe UI', sans-serif;
                font-size: 12px;
            }}
            QLabel {{
                color: {texto};
            }}
            QLabel#label_branch {{
                color: {cor_branch};
                font-weight: bold;
            }}
            QTreeWidget, QListWidget {{
                background-color: {fundo};
                color: {texto};
                border: 1px solid {borda};
                font-family: Consolas;
                font-size: 11px;
            }}
            QTreeWidget::item:hover, QListWidget::item:hover {{
                background-color: {hover};
            }}
            QTreeWidget::item:selected, QListWidget::item:selected {{
                background-color: {selecionado};
            }}
            QLineEdit, QTextEdit, QPlainTextEdit {{
                background-color: {input_fundo};
                color: {input_texto};
                border: 1px solid {borda};
                border-radius: 3px;
                padding: 4px;
            }}
            QPushButton {{
                background-color: {btn_fundo};
                color: {btn_texto};
                border: none;
                padding: 5px 12px;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
            }}
            QPushButton#btn_commit {{
                background-color: {commit_fundo};
                color: {commit_texto};
                font-weight: bold;
            }}
            QPushButton#btn_commit:hover {{
                background-color: {commit_hover};
            }}
        """)

        # Repassa o tema para o terminal Git
        if hasattr(self, "_terminal") and self._terminal:
            self._terminal.atualizar_tema()
        from COMPARTILHADO_.UTILITARIOS.tema_widgets import (
            aplicar_tema_widget_tree,
        )
        aplicar_tema_widget_tree(self, tema_global())
        tela_projeto = getattr(self, "_tela_projeto", None)
        atualizar_tema_projeto = getattr(tela_projeto, "atualizar_tema", None)
        if callable(atualizar_tema_projeto):
            atualizar_tema_projeto(tema_global())

    def atualizar_tema(self, tema: dict = None):
        """Chamado pelo hot-reload do gerenciador_tema."""
        self._tema = tema or tema_global().dados()
        self._aplicar_tema()

    # ── Navegação entre telas ─────────────────────────────────────────

    def _ir_para_entrar(self):
        log.info(_ARQ, "_ir_para_entrar", "voltando para tela 1")
        self._pilha.setCurrentIndex(_TELA_ENTRAR)

    def _ir_para_conta(self):
        log.info(_ARQ, "_ir_para_conta", "indo para tela 2")
        self._projeto_atual = self._projeto_valido()
        self._tela_conta.atualizar_usuario()
        self._tela_conta.set_projeto(self._projeto_atual)
        self._pilha.setCurrentIndex(_TELA_CONTA)

    def _ir_para_projeto(self, caminho: str):
        log.ok(_ARQ, "_ir_para_projeto", f"projeto: {caminho}")
        self._mostrar_projeto(caminho, emitir_projeto_baixado=True)

    def _projeto_valido(self, caminho: str | None = None) -> str | None:
        valor = caminho if caminho is not None else self._projeto_atual
        if not valor:
            return None
        try:
            projeto = Path(valor).resolve()
            return str(projeto) if projeto.is_dir() else None
        except (OSError, RuntimeError, TypeError, ValueError):
            return None

    def _mostrar_projeto(
        self, caminho: str, *, emitir_projeto_baixado: bool = False
    ) -> None:
        projeto = self._projeto_valido(caminho)
        if not projeto:
            self._projeto_atual = None
            self._ir_para_conta()
            return

        self._projeto_atual = projeto
        self._tela_conta.set_projeto(projeto)
        if self._tela_projeto._caminho != projeto:
            self._tela_projeto.abrir_projeto(projeto)
        self._pilha.setCurrentIndex(_TELA_PROJETO)
        if emitir_projeto_baixado:
            self.projeto_baixado.emit(projeto)

    def _abrir_projeto_atual(self, caminho: str) -> None:
        self._mostrar_projeto(caminho)

    def _ao_autenticado(self) -> None:
        self._tela_conta.atualizar_usuario()
        projeto = self._projeto_valido()
        if projeto and config_github().esta_logado():
            if self._tela_projeto._caminho == projeto:
                self._tela_projeto.atualizar_conta()
            self._mostrar_projeto(projeto)
        else:
            self._ir_para_conta()

    def _ao_push_realizado(self) -> None:
        projeto = self._projeto_valido()
        if projeto and config_github().esta_logado():
            self._mostrar_projeto(projeto)
        self.push_realizado.emit()

    def _ao_atualizacao_realizada(self) -> None:
        projeto = self._projeto_valido()
        if projeto and config_github().esta_logado():
            self._mostrar_projeto(projeto)

    def _ao_criar_projeto(self):
        log.info(_ARQ, "_ao_criar_projeto", "solicitando criação de projeto")
        self.criar_projeto_solicitado.emit()

    def _ao_adicionar_conta(self):
        self._terminal.info("Faça login na outra conta do GitHub")
        self._pilha.setCurrentIndex(_TELA_ENTRAR)

    def _ao_conta_trocada(self):
        self.atualizar_conta()

    def abrir_conta_token(self) -> None:
        """Abre a tela de login para trocar ou cadastrar um token pessoal."""
        self._pilha.setCurrentIndex(_TELA_ENTRAR)
        self._tela_entrar.focar_token()

    # ── API pública (chamada pelo App_.py) ────────────────────────────

    def set_arquivo_ativo(self, caminho_arquivo: str):
        """Pass-through: notifica GitUIProjeto sobre o arquivo em foco no editor."""
        if self._pilha.currentIndex() == _TELA_PROJETO:
            self._tela_projeto.set_arquivo_ativo(caminho_arquivo)

    def atualizar_conta(self):
        """Atualiza a UI Git após a troca central de conta GitHub."""
        self._tela_conta.atualizar_usuario()
        self._tela_projeto.atualizar_conta()
        if self._projeto_valido():
            self._mostrar_projeto(self._projeto_atual)
        elif config_github().esta_logado():
            self._pilha.setCurrentIndex(_TELA_CONTA)
        else:
            self._pilha.setCurrentIndex(_TELA_ENTRAR)

    def set_projeto(self, caminho: str):
        log.info(_ARQ, "set_projeto", f"projeto definido externamente: {caminho}")
        self._projeto_atual = self._projeto_valido(caminho)
        self._tela_conta.set_projeto(self._projeto_atual)

        if not self._projeto_atual:
            if config_github().esta_logado():
                self._ir_para_conta()
            else:
                self._pilha.setCurrentIndex(_TELA_ENTRAR)
            return

        if config_github().esta_logado():
            self._mostrar_projeto(self._projeto_atual)
            return

        from .git_gerente import GerenciadorGit
        git = GerenciadorGit()
        if git.tem_git(self._projeto_atual):
            self._mostrar_projeto(self._projeto_atual)
            log.ok(_ARQ, "set_projeto", "projeto com .git → tela 3")
        else:
            self._tela_conta.atualizar_usuario()
            self._pilha.setCurrentIndex(_TELA_CONTA)
            log.info(_ARQ, "set_projeto", "projeto sem .git → tela 2")
