# 📁 _MOTORES_/Git/c__git_ui_projeto/_projeto.py
"""
Tela 3 — GitUIProjeto
Exibida quando há um projeto aberto com Git configurado.
"""
import os
import re
import threading
import webbrowser
from html import escape as _html_escape
from urllib.parse import urlparse
from PySide6.QtCore    import Qt, Signal, QSize
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QInputDialog, QTabWidget, QTextEdit, QDialog, QDialogButtonBox,
    QPushButton, QMenu, QSplitter, QSizePolicy,
    QListWidget, QListWidgetItem,
    QLineEdit,
)
from PySide6.QtGui import QColor, QFont
from shiboken6 import isValid as _cpp_is_valid
from ..git_config   import config_github
from ..conta_exibicao import (
    extrair_repositorio_github,
    formatar_rotulo_repositorio,
    formatar_rotulo_conta,
    formatar_tooltip_conta,
)
from ..git_api      import GitHubAPI
from ..git_gerente  import GerenciadorGit
from ..git_terminal import GitTerminal
from ..git_ui_utils import _em_thread, _botao, _sep
from ..b__git_ui_conta import _DialogPublicar as _DialogCriarRepositorio
from ..git_ignore_global import ignore_global_git
from ..git_callback_safety import formatar_rotulo_botao_salvar
from LOG_.log import log
from COMPARTILHADO_.UTILITARIOS.icones       import icone_tema
from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup as HenPopup
from COMPARTILHADO_.UTILITARIOS.tema_widgets import (
    aplicar_tema_widget_tree,
    paleta_widgets,
)
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_ import (
    COR_GIT_TEXTO_NEUTRO,
    COR_INFO,
    LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
    VERDE,
)
from _NUCLEO_.contratos import CapabilityUnavailable, GitHost
from COMPARTILHADO_.projeto_arquivos import (
    ler_metadados_projeto,
    localizar_readme,
    sugerir_descricao_repositorio,
)
from COMPARTILHADO_.gitignore_projeto import garantir_gitignore
from COMPARTILHADO_.licenca_repositorio import (
    criar_arquivo_licenca,
    localizar_arquivo_licenca,
)
from COMPARTILHADO_.versionamento import (
    gravar_versao,
    obter_proxima_versao,
    obter_versao_atual,
    preparar_versao_commit,
)
from ._paineis_status_diff        import _PainelStatus, _PainelDiferencas
from ._paineis_branches_guardados import _PainelRamificacoes, _PainelGuardados
from ._paineis_historico          import _PainelHistoricoVersoes, _PainelHistoricoArquivo
from ._paineis_git_controles import (
    PainelIgnoreGlobal,
    PainelCommitsPendentes,
    PainelBloqueados,
    _formatar_tamanho,
)

_ARQ = "c__git_ui_projeto/_projeto.py"


def _qobject_valido(objeto) -> bool:
    if objeto is None:
        return False
    try:
        return bool(_cpp_is_valid(objeto))
    except (RuntimeError, TypeError):
        return False


def _descricao_painel(texto: str) -> QLabel:
    label = QLabel(texto)
    label.setWordWrap(True)
    cor = tema_global().cor("interface.texto", "#888888")
    label.setStyleSheet(
        f"font-size:10px; color:{cor}; padding:2px 0 6px 0;"
        " background:transparent;"
    )
    return label


def _push_bloqueado_por_segredo(erro: str) -> bool:
    """Identifica bloqueios do GitHub Push Protection (GH013)."""
    texto = (erro or "").casefold()
    marcadores = (
        "gh013",
        "push protection",
        "secret scanning",
        "cannot contain secrets",
        "secrets detected",
        "repository rule violations",
        "não foi possível conter segredos",
        "segredos detectados",
    )
    return any(marcador in texto for marcador in marcadores)


def _push_rejeitado_por_historico_divergente(erro: str) -> bool:
    """Mantido para compatibilidade com consumidores antigos do módulo."""
    return GerenciadorGit._push_rejeitado_por_historico_divergente(erro)


def _locais_segredos_detectados(erro: str) -> list[str]:
    """Extrai só caminhos/linhas do diagnóstico, nunca links de desbloqueio."""
    locais = []
    for linha in (erro or "").splitlines():
        match = re.search(r"\b(?:path|caminho)\s*:\s*([^\r\n]+)", linha, re.I)
        if not match:
            continue
        local = match.group(1).strip()
        if local and "://" not in local and local not in locais:
            locais.append(local)
        if len(locais) == 5:
            break
    return locais


def _popup_falha_git(parent, titulo: str, mensagem: str) -> None:
    HenPopup.escolher(
        titulo,
        mensagem,
        opcoes=["Fechar"],
        parent=parent,
    )


class _DialogSelecionarRepositorio(QDialog):
    """Lista os repositórios da conta ativa para trocar o origin."""

    def __init__(self, repositorio_atual: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Trocar repositório")
        self.setMinimumSize(430, 330)
        self._repositorio_atual = repositorio_atual
        self._repositorios: list[dict] = []

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(14, 14, 14, 14)
        raiz.setSpacing(8)

        titulo = QLabel("Escolha o repositório que este projeto deve usar:")
        titulo.setStyleSheet("font-size:11px; color:#c9d1d9;")
        titulo.setWordWrap(True)
        raiz.addWidget(titulo)

        self._status = QLabel("Carregando repositórios...")
        self._status.setStyleSheet("font-size:10px; color:#777;")
        raiz.addWidget(self._status)

        self._lista = QListWidget()
        self._lista.setStyleSheet("""
            QListWidget {
                background:#0a0a0a; color:#c9d1d9;
                border:1px solid #2a2a2a; font-size:11px;
            }
            QListWidget::item { padding:7px 8px; }
            QListWidget::item:selected { background:#1e3a5f; }
        """)
        self._lista.itemDoubleClicked.connect(lambda _item: self.accept())
        raiz.addWidget(self._lista, 1)

        self._botoes = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        self._botoes.button(QDialogButtonBox.Ok).setText("Usar repositório")
        self._botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self._botoes.button(QDialogButtonBox.Ok).setEnabled(False)
        self._botoes.accepted.connect(self._aceitar_selecionado)
        self._botoes.rejected.connect(self.reject)
        raiz.addWidget(self._botoes)

    def definir_repositorios(self, repositorios: list[dict] | None):
        self._repositorios = repositorios or []
        self._lista.clear()

        if not self._repositorios:
            self._status.setText(
                "Nenhum repositório foi encontrado ou não foi possível carregá-los."
            )
            self._botoes.button(QDialogButtonBox.Ok).setEnabled(False)
            return

        for repositorio in self._repositorios:
            nome = str(repositorio.get("name", "")).strip()
            if not nome:
                continue
            visibilidade = "Privado" if repositorio.get("private") else "Público"
            item = QListWidgetItem(f"{nome}  —  {visibilidade}")
            item.setData(Qt.UserRole, repositorio)
            self._lista.addItem(item)

        self._status.setText(
            f"{self._lista.count()} repositório(s) disponível(is)."
        )
        if self._lista.count():
            self._lista.setCurrentRow(0)
            self._botoes.button(QDialogButtonBox.Ok).setEnabled(True)
        else:
            self._botoes.button(QDialogButtonBox.Ok).setEnabled(False)

    def repositorio_selecionado(self) -> dict | None:
        item = self._lista.currentItem()
        if item is None:
            return None
        valor = item.data(Qt.UserRole)
        return valor if isinstance(valor, dict) else None

    def _aceitar_selecionado(self):
        if self.repositorio_selecionado():
            self.accept()


class _DialogArquivosIgnorados(QDialog):
    """Mostra arquivos ignorados sem adicioná-los ao repositório."""

    def __init__(self, caminhos: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Arquivos ignorados pelo Git")
        self.setMinimumSize(480, 340)

        raiz = QVBoxLayout(self)
        aviso = QLabel(
            "O Git não inclui estes arquivos automaticamente. "
            "Confira a lista antes de alterar o .gitignore."
        )
        aviso.setWordWrap(True)
        raiz.addWidget(aviso)

        lista = QTextEdit()
        lista.setReadOnly(True)
        lista.setPlainText("\n".join(caminhos))
        raiz.addWidget(lista, 1)

        botoes = QHBoxLayout()
        copiar = QPushButton("Copiar lista")
        fechar = QPushButton("Fechar")
        copiar.clicked.connect(
            lambda: QApplication.clipboard().setText("\n".join(caminhos))
        )
        fechar.clicked.connect(self.accept)
        botoes.addWidget(copiar)
        botoes.addStretch()
        botoes.addWidget(fechar)
        raiz.addLayout(botoes)


# ══════════════════════════════════════════════════════════════════════
# Tela 3 — GitUIProjeto
# ══════════════════════════════════════════════════════════════════════

class GitUIProjeto(QWidget):
    """
    Terceira tela do painel GitHub.
    Exibida quando há um projeto aberto com Git configurado.

    Botões em grade 2×2: Salvar / Enviar / Baixar / Histórico.
    Botão "🌿 Ver alterações" abre aba Git no terminal central.
    Clique no nome do projeto abre o GitHub no navegador.
    """

    commit_realizado        = Signal()        # sinal para o Núcleo registrar o commit
    push_realizado          = Signal()        # sinal para o Núcleo exportar após push
    atualizacao_realizada   = Signal()        # pull concluído com sucesso

    def __init__(
        self, terminal: GitTerminal, host: GitHost | None = None, parent=None
    ):
        super().__init__(parent)
        self._terminal          = terminal
        self._host              = host
        self._git               = GerenciadorGit()
        self._api               = GitHubAPI()
        self._caminho           : str = ""
        self._escopos_github_ativos: list[str] | None = None
        self._geracao_escopos_github = 0
        self._pontes            : list = []
        self._evento_cancelamento_git = None
        self._operacao_em_andamento = False
        self._cursor_operacao_original = None
        self._cursor_operacao_definido = False
        self._commits_pendentes_cache: dict | None = None
        self._aba_github = None
        self._abas_alteracoes = None
        self._abas_avancado = None
        self._painel_commits_pendentes = None
        self._painel_arquivos_bloqueados = None
        self._painel_ignore_completo = None
        self._tamanho_alteracoes_bytes: int | None = None
        self._caminho_tamanho_em_calculo = ""
        self._caminho_versao_em_calculo = ""
        self._cb_fechar_projeto = None
        self._cb_sair           = None
        self._cb_abrir_conta_token = None
        self._cb_conta_trocada = None
        self._cb_recriar_tela = None
        self._painel_terminal = None
        self._painel_terminal_destruido = False

        self._construir_ui()
        self.push_realizado.connect(self._ao_push_concluido)

    def set_callback_fechar_projeto(self, fn):
        self._cb_fechar_projeto = fn

    def set_callback_sair(self, fn):
        self._cb_sair = fn

    def set_callback_abrir_conta_token(self, fn):
        self._cb_abrir_conta_token = fn

    def set_callback_conta_trocada(self, fn):
        self._cb_conta_trocada = fn

    def set_callback_recriar_tela(self, fn):
        self._cb_recriar_tela = fn

    def atualizar_tema(self, tema=None):
        """Atualiza o tema da tela e do painel Git aberto no terminal central."""
        tema = tema or tema_global()
        if not _qobject_valido(self):
            return
        aplicar_tema_widget_tree(self, tema)
        paleta = paleta_widgets(tema)
        if _qobject_valido(getattr(self, "_btn_ver_alteracoes", None)):
            self._btn_ver_alteracoes.setStyleSheet(f"""
                QPushButton {{
                    background: {paleta["selecionado"]};
                    color: {paleta["texto"]};
                    border: 1px solid {paleta["borda"]};
                    border-radius: 4px;
                    padding: 6px 10px;
                    text-align: left;
                }}
                QPushButton:hover {{ background: {paleta["hover"]}; }}
                QPushButton:disabled {{ color: {paleta["texto_fraco"]}; }}
            """)
        if _qobject_valido(getattr(self, "_lbl_info", None)):
            self._lbl_info.setStyleSheet(
                f"font-size:10px; color:{paleta['texto_fraco']}; "
                f"background:{paleta['painel']}; padding:0 8px 4px 8px;"
            )
        if _qobject_valido(getattr(self, "_lbl_conta_lateral", None)):
            self._atualizar_rotulo_conta_lateral()
        painel = getattr(self, "_painel_terminal", None)
        if not _qobject_valido(painel):
            return
        aplicar_tema_widget_tree(painel, tema)
        commits = getattr(self, "_painel_commits_pendentes", None)
        if commits is not None and hasattr(commits, "atualizar_tema"):
            commits.atualizar_tema(tema)
        historico = getattr(self, "_painel_historico_inline", None)
        layout = historico.layout() if historico is not None else None
        painel_historico = layout.itemAt(0).widget() if layout and layout.count() else None
        if painel_historico is not None and hasattr(painel_historico, "atualizar_tema"):
            painel_historico.atualizar_tema(tema)

    def _abrir_painel_git(self):
        if self._host is None:
            self._terminal.aviso("O núcleo não forneceu o serviço para abrir a aba Git.")
            return

        painel = getattr(self, "_painel_terminal", None)
        if self._painel_terminal_destruido or (
            painel is not None and not _qobject_valido(painel)
        ):
            self._painel_terminal = None
            self._painel_terminal_destruido = True
            recriar = self._cb_recriar_tela
            if callable(recriar):
                tela = recriar()
                abrir = getattr(tela, "_abrir_painel_git", None)
                if callable(abrir):
                    abrir()
                return
            self._terminal.erro(
                "A aba Git foi fechada. Reabra a tela do projeto para recriá-la."
            )
            return

        widget = self.montar_painel_terminal()
        self._atualizar_aba_por_indice(0)
        try:
            resultado = self._host.open_git_panel(widget)
        except Exception as exc:
            self._terminal.erro(f"Não foi possível abrir o painel Git: {exc}")
            return
        if isinstance(resultado, CapabilityUnavailable):
            self._terminal.aviso(resultado.message)

    # ── UI ────────────────────────────────────────────────────────────

    def _construir_ui(self):
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        _estilo_menu = """
            QMenu {
                background:#0d0d0d; color:#c9d1d9;
                border:1px solid #2a2a2a; font-size:10px;
            }
            QMenu::item { padding:5px 16px; }
            QMenu::item:selected { background:#1e3a5f; }
            QMenu::separator { height:1px; background:#2a2a2a; margin:2px 8px; }
        """

        # ── Cabeçalho ─────────────────────────────────────────────────
        cab = QWidget()
        cab.setStyleSheet("background:#0d0d0d;")
        lay_cab = QHBoxLayout(cab)
        lay_cab.setContentsMargins(8, 6, 8, 6)
        lay_cab.setSpacing(4)

        lbl_titulo = QLabel("GITHUB")
        lbl_titulo.setStyleSheet("font-size:11px; font-weight:bold; color:#4ec994;")

        # O seletor mostra apenas o repositório associado ao remote origin.
        self._lbl_projeto = QPushButton("Nenhum repositório ▾")
        self._lbl_projeto.setStyleSheet("""
            QPushButton {
                font-size:10px; color:#4ec994;
                background:transparent; border:none;
                text-align:right; padding:0 2px;
            }
            QPushButton:hover { color:#6ef0b4; }
            QPushButton:focus { outline: none; }
        """)
        self._lbl_projeto.setCursor(Qt.PointingHandCursor)
        self._lbl_projeto.clicked.connect(self._abrir_menu_projeto)

        lay_cab.addWidget(lbl_titulo)
        lay_cab.addStretch()
        lay_cab.addWidget(self._lbl_projeto)
        raiz.addWidget(cab)

        self._lbl_conta_lateral = QLabel("Desconectado")
        self._lbl_conta_lateral.setStyleSheet(
            "font-size:10px; font-weight:bold; color:#888; "
            "padding:0 8px 4px 8px; background:#0d0d0d;"
        )
        self._lbl_conta_lateral.setToolTip(
            "Conta GitHub desconectada\n"
            "Escopos ativos: nenhum\n"
            "Repositório: não identificado"
        )
        raiz.addWidget(self._lbl_conta_lateral)

        # Info de ramificação + hash
        self._lbl_info = QLabel("")
        self._lbl_info.setStyleSheet(
            "font-size:10px; color:#555; background:#0d0d0d; padding:0 8px 4px 8px;"
        )
        raiz.addWidget(self._lbl_info)

        raiz.addWidget(_sep())

        # ── Botão para abrir aba Git no terminal central ───────────────
        corpo = QWidget()
        corpo.setStyleSheet("background:#0d0d0d;")
        lay_corpo = QVBoxLayout(corpo)
        lay_corpo.setContentsMargins(8, 8, 8, 8)
        lay_corpo.setSpacing(6)

        self._btn_ver_alteracoes = _botao("  Ver alterações")
        self._btn_ver_alteracoes.setIcon(icone_tema("mdi.source-branch"))
        self._btn_ver_alteracoes.setIconSize(QSize(14, 14))
        self._btn_ver_alteracoes.clicked.connect(self._abrir_painel_git)
        lay_corpo.addWidget(self._btn_ver_alteracoes)

        raiz.addWidget(corpo)

        # Subpainéis e botões criados mas não exibidos aqui — usados pela aba Git no terminal
        self._btn_salvar    = _botao("  Salvar no Git")
        self._btn_salvar.setIcon(icone_tema("mdi.content-save"))
        self._btn_salvar.setIconSize(QSize(14, 14))
        self._btn_salvar.setToolTip(
            "Salva um ponto de restauração local do projeto.\n"
            "Não envia nada para a internet."
        )
        self._entrada_mensagem_commit = QLineEdit()
        self._entrada_mensagem_commit.setPlaceholderText(
            "Mensagem da versão (opcional)"
        )
        self._entrada_mensagem_commit.setFixedHeight(30)
        self._entrada_mensagem_commit.setStyleSheet(
            "QLineEdit { background:#0a0a0a; color:#c9d1d9;"
            " border:1px solid #2a2a2a; border-radius:3px;"
            " padding:5px 7px; font-size:10px; }"
            "QLineEdit:focus { border-color:#4ec994; }"
        )

        self._btn_enviar    = _botao("  Enviar pro GitHub")
        self._btn_enviar.setIcon(icone_tema("mdi.cloud-upload"))
        self._btn_enviar.setIconSize(QSize(14, 14))
        self._btn_enviar.setToolTip(
            "Envia as versões salvas localmente para o GitHub.\n"
            "Requer conexão com a internet."
        )

        self._btn_atualizar = _botao("  Atualizar do GitHub")
        self._btn_atualizar.setIcon(icone_tema("mdi.cloud-download"))
        self._btn_atualizar.setIconSize(QSize(14, 14))
        self._btn_atualizar.setToolTip(
            "Baixa atualizações do GitHub para o seu computador.\n"
            "Use quando outra pessoa enviou mudanças pro mesmo projeto."
        )

        self._btn_historico = _botao("  Histórico")
        self._btn_historico.setIcon(icone_tema("mdi.history"))
        self._btn_historico.setIconSize(QSize(14, 14))
        self._btn_historico.setToolTip(
            "Mostra todas as versões salvas e permite restaurar uma anterior."
        )

        self._btn_salvar.clicked.connect(self._ao_salvar)
        self._btn_salvar.setText(formatar_rotulo_botao_salvar(""))
        self._btn_enviar.clicked.connect(self._ao_enviar)
        self._btn_atualizar.clicked.connect(self._ao_atualizar)
        self._btn_historico.clicked.connect(self._ao_historico)

        self._painel_status            = _PainelStatus(self._git, self._terminal)
        self._painel_diferencas        = _PainelDiferencas(self._git)
        self._painel_ramificacoes      = _PainelRamificacoes(self._git, self._terminal)
        self._painel_guardados         = _PainelGuardados(self._git, self._terminal)
        self._painel_historico_arquivo = _PainelHistoricoArquivo(self._git, self._terminal)

        # O histórico fica dentro da mesma aba de salvamento.
        self._painel_historico_inline = QWidget()
        self._painel_historico_inline.setStyleSheet("background:#0d0d0d;")
        _lay_hist_inline = QVBoxLayout(self._painel_historico_inline)
        _lay_hist_inline.setContentsMargins(0, 0, 0, 0)
        _lay_hist_inline.setSpacing(0)
        _lay_hist_inline.addWidget(
            QLabel("As versões salvas aparecerão aqui.")
        )
        self._painel_ignore_global = PainelIgnoreGlobal(
            ignore_global_git(),
            self._git._cmd_git(),
            self._ao_limpar_bloqueados_cache_git,
        )
        self._painel_arquivos_bloqueados = PainelBloqueados(
            self._ao_remover_bloqueado_indice,
            self._ao_purgar_bloqueado_pendente,
            self._ao_adicionar_bloqueado_ignore_global,
            self._ao_remover_bloqueado_ignore_global,
        )
        self._entrada_mensagem_commit.textChanged.connect(
            self._atualizar_rotulo_botao_salvar
        )

        self._arquivo_ativo = ""   # caminho absoluto do arquivo aberto no editor

        self._estilo_menu = _estilo_menu

        # Labels e botão para o painel GitHub no terminal
        self._gh_lbl_repo_url = QLabel("nenhum")
        self._gh_lbl_repo_url.setStyleSheet(
            "font-size:10px; color:#888; padding:2px 8px; background:transparent;"
        )
        self._gh_lbl_repo_url.setWordWrap(True)

        self._gh_lbl_usuario = QLabel("")
        self._gh_lbl_usuario.setStyleSheet(
            "font-size:10px; color:#4ec994; padding:6px 8px 0 8px;"
        )
        self._gh_lbl_estado = QLabel("")
        self._gh_lbl_estado.setStyleSheet(
            "font-size:10px; color:#555; padding:2px 8px 8px 8px;"
        )
        self._gh_lbl_escopos = QLabel("Permissões do token: aguardando consulta.")
        self._gh_lbl_escopos.setWordWrap(True)
        self._gh_lbl_escopos.setTextFormat(Qt.TextFormat.RichText)
        self._gh_lbl_escopos.setStyleSheet(
            "font-size:10px; color:#888; padding:2px 8px 8px 8px;"
        )
        self._btn_gerenciar_token = _botao("  Trocar token ou consultar o guia")
        self._btn_gerenciar_token.clicked.connect(self._abrir_guia_token)
        self._btn_sair_conta = _botao("  Desconectar conta")
        self._btn_sair_conta.clicked.connect(self._acao_sair_conta)
        self._btn_reconectar = _botao("  Trocar repositório")
        self._btn_reconectar.setIcon(icone_tema("mdi.link-variant"))
        self._btn_reconectar.setIconSize(QSize(14, 14))
        self._btn_reconectar.setToolTip(
            "Trocar o repositório remoto deste projeto."
        )
        self._btn_reconectar.clicked.connect(self._acao_trocar_repo)

        self._btn_desvincular = _botao("  Desvincular remoto")
        self._btn_desvincular.setIcon(icone_tema("mdi.link-off"))
        self._btn_desvincular.setIconSize(QSize(14, 14))
        self._btn_desvincular.setToolTip(
            "Remove o vínculo local. Não apaga arquivos nem o repositório no GitHub."
        )
        self._btn_desvincular.clicked.connect(self._acao_desvincular_repo)

        self._btn_deletar_repo = _botao("  Apagar repositório no GitHub")
        self._btn_deletar_repo.setIcon(icone_tema("mdi.delete-forever"))
        self._btn_deletar_repo.setIconSize(QSize(14, 14))
        self._btn_deletar_repo.setToolTip(
            "Apaga permanentemente o repositório remoto no GitHub."
        )
        self._btn_deletar_repo.clicked.connect(self._acao_deletar_repo)

        self._btn_apagar_git_local = _botao("Apagar Git local (resetar)")
        self._btn_apagar_git_local.setToolTip(
            "Remove o histórico e os metadados Git locais. Os arquivos do projeto "
            "permanecem no computador; o GitHub não é alterado."
        )
        self._btn_apagar_git_local.clicked.connect(self._ao_apagar_git_local)

    # ── API pública ───────────────────────────────────────────────────

    def abrir_projeto(self, caminho: str):
        self._terminal.limpar_acao_recuperacao()
        self._caminho = caminho
        self._tamanho_alteracoes_bytes = None
        self._caminho_tamanho_em_calculo = ""
        self._atualizar_rotulo_botao_salvar()
        self._reconciliar_versao_git(caminho)
        self._carregar_tamanho_alteracoes()
        self._btn_historico.setEnabled(True)
        nome = os.path.basename(caminho)
        self._lbl_info.setWordWrap(True)
        self._lbl_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        tem_git_local = self._git.eh_repositorio_git(caminho)
        if tem_git_local:
            branch = self._git.branch_atual(caminho)
            self._btn_ver_alteracoes.setText(f"  {branch}")
            ultimo_commit = self._git._executar(
                ["log", "-1", "--format=%h %s"],
                caminho,
            )
            if ultimo_commit.ok and ultimo_commit.saida.strip():
                self._lbl_info.setText(
                    ultimo_commit.saida.strip()
                )
            else:
                self._lbl_info.setText("Repositório inicializado · sem commits")
        else:
            self._btn_ver_alteracoes.setText("  Git não inicializado")
            self._lbl_info.setText("")

        self._terminal.info(f"Projeto aberto: {nome}")
        if tem_git_local:
            self._terminal.info(f"Ramificação: {branch}")
        else:
            self._terminal.info("Repositório ainda não inicializado")

        tem_remoto = self._atualizar_estado_remoto()
        self._carregar_escopos_github()
        if tem_remoto:
            self._terminal.ok("Repositório conectado ao GitHub")
        else:
            self._terminal.info("Repositório ainda não conectado ao GitHub")

        self._atualizar_aba_atual()

    def _abrir_menu_projeto(self):
        """Abre o seletor único de repositório e suas ações."""
        if not self._caminho:
            return

        menu = QMenu(self)
        menu.setStyleSheet(self._estilo_menu)
        if self._url_origin():
            abrir = menu.addAction("Abrir no GitHub")
            abrir.setIcon(icone_tema("mdi.github"))
            abrir.triggered.connect(self._acao_abrir_github)
            trocar = menu.addAction("Trocar repositório")
            trocar.triggered.connect(self._acao_trocar_repo)
            menu.addSeparator()
            desvincular = menu.addAction("Desvincular repositório")
            desvincular.triggered.connect(self._acao_desvincular_repo)
        else:
            criar = menu.addAction("Criar repositório no GitHub")
            criar.setIcon(icone_tema("mdi.github"))
            criar.triggered.connect(self._acao_criar_repo)
            conectar = menu.addAction("Conectar repositório existente")
            conectar.triggered.connect(self._acao_trocar_repo)

        contas = config_github().contas()
        if contas:
            menu.addSeparator()
            trocar_conta = menu.addMenu("Trocar conta GitHub")
            for conta in contas:
                login = conta["login"]
                nome = conta.get("nome") or login
                acao_conta = trocar_conta.addAction(f"@{login} — {nome}")
                acao_conta.setCheckable(True)
                acao_conta.setChecked(login == config_github().login)
                acao_conta.triggered.connect(
                    lambda _checked=False, conta_login=login:
                    self._trocar_conta_github(conta_login)
                )
            excluir_conta = menu.addMenu("Excluir conta cadastrada")
            for conta in contas:
                login = conta["login"]
                acao_excluir = excluir_conta.addAction(f"Excluir @{login}")
                acao_excluir.triggered.connect(
                    lambda _checked=False, conta_login=login:
                    self._excluir_conta_github(conta_login)
                )

        if config_github().esta_logado():
            menu.addSeparator()
            sair = menu.addAction("Sair da conta")
            sair.setIcon(icone_tema("mdi.logout"))
            sair.triggered.connect(self._acao_sair_conta)

        menu.exec(self._lbl_projeto.mapToGlobal(
            self._lbl_projeto.rect().bottomLeft()
        ))

    def _trocar_conta_github(self, login: str) -> None:
        if not config_github().ativar_conta(login):
            self._terminal.erro("Conta salva não encontrada.")
            return
        if self._cb_conta_trocada:
            self._cb_conta_trocada()
        else:
            self.atualizar_conta()
        self._terminal.ok(f"Conta ativa: @{login}")

    def _excluir_conta_github(self, login: str) -> None:
        if not HenPopup.confirmar(
            "Excluir conta cadastrada",
            f"Excluir a conta @{login} deste dispositivo?",
            informativo=(
                "Somente o token e os dados salvos desta conta serão removidos "
                "da hen-IDE. As outras contas não serão alteradas. "
                "O token não será revogado no GitHub."
            ),
            sim="Excluir conta",
            nao="Cancelar",
            parent=self,
        ):
            return
        if not config_github().remover_conta(login):
            self._terminal.erro("A conta não foi encontrada na lista salva.")
            return
        if self._cb_conta_trocada:
            self._cb_conta_trocada()
        else:
            self.atualizar_conta()
        self._terminal.info(f"Conta @{login} removida deste dispositivo.")

    def _acao_abrir_github(self):
        if not self._caminho:

            return

        url = self._url_origin()
        if url.startswith("git@github.com:"):
            url = "https://github.com/" + url[len("git@github.com:"):].removesuffix(".git")
        elif url.endswith(".git"):
            url = url.removesuffix(".git")
        if url.startswith("https://"):
            webbrowser.open(url)
            log.info(_ARQ, "_acao_abrir_github", f"abrindo: {url}")
        else:
            self._terminal.aviso("Repositório remoto não encontrado")

    def _acao_trocar_repo(self):
        if not self._caminho:
            return

        if not config_github().esta_logado():
            self._terminal.erro(
                "Nenhuma sessão ativa — entre no GitHub para escolher um repositório."
            )
            return

        remoto_atual = self._url_origin()
        dialogo = _DialogSelecionarRepositorio(remoto_atual, parent=self)

        def _carregar():
            return self._api.listar_repositorios()

        ponte = _em_thread(
            _carregar,
            dialogo.definir_repositorios,
            dialogo,
        )
        self._pontes.append(ponte)

        if dialogo.exec() != QDialog.Accepted:
            return

        repositorio = dialogo.repositorio_selecionado()
        url_final = str((repositorio or {}).get("clone_url", "")).strip()
        nome = str((repositorio or {}).get("name", "")).strip()
        if not url_final or not nome:
            self._terminal.erro("O repositório selecionado não possui endereço válido")
            return

        if remoto_atual and remoto_atual.rstrip("/").removesuffix(".git") == url_final.rstrip("/").removesuffix(".git"):
            self._terminal.info(f"Este projeto já está vinculado a '{nome}'")
            return

        if not HenPopup.confirmar(
            "Trocar repositório",
            f"Vincular este projeto a <b>{nome}</b>?",
            informativo=(
                "O vínculo remoto local atual será substituído. "
                "Nenhum arquivo local será apagado."
            ),
            parent=self,
        ):
            return

        self._bloquear_botoes(True)
        caminho = self._caminho
        preparado, erro_preparo = self._garantir_git_local(caminho)
        r = (
            self._git.definir_remoto(caminho, url_final, config_github().token)
            if preparado
            else None
        )
        self._bloquear_botoes(False)
        if not preparado:
            self._terminal.erro(erro_preparo)
            return
        if r.ok:
            self._terminal.ok(f"Repositório vinculado: {nome}")
            self._atualizar_estado_remoto()
            self._atualizar_info()
            self._atualizar_historico_e_pendentes()
        else:
            self._terminal.erro(f"Falha ao vincular repositório: {r.erro}")

    def _acao_desvincular_repo(self):
        if not _qobject_valido(self):
            return
        if not self._caminho or not self._verificar_remoto():
            if _qobject_valido(self._terminal):
                self._terminal.info(
                    "Este projeto não possui repositório remoto vinculado"
                )
            return

        if not HenPopup.confirmar(
            "Desvincular repositório",
            "Remover o vínculo remoto deste projeto?",
            informativo=(
                "Os arquivos e o histórico local serão mantidos. "
                "O repositório no GitHub não será apagado."
            ),
            parent=self,
        ):
            return

        if not _qobject_valido(self):
            return
        r = self._git.remover_remoto(self._caminho)
        if not _qobject_valido(self):
            return
        if r.ok:
            if _qobject_valido(self._terminal):
                self._terminal.ok(
                    "Repositório desvinculado. Arquivos locais mantidos."
                )
            self._atualizar_estado_remoto()
        else:
            if _qobject_valido(self._terminal):
                self._terminal.erro(f"Falha ao desvincular: {r.erro}")

    def _acao_criar_repo(self):
        token = config_github().token
        if not token:
            self._terminal.erro("Nenhuma sessão ativa — faça login primeiro")
            return

        nome_sugerido = os.path.basename(os.path.normpath(self._caminho))
        metadados = ler_metadados_projeto(self._caminho)
        nome_sugerido = metadados.get("nome") or nome_sugerido
        descricao_sugerida = (
            metadados.get("descricao")
            or sugerir_descricao_repositorio(self._caminho)
        )
        dialogo = _DialogCriarRepositorio(
            nome_sugerido,
            descricao_sugerida,
            parent=self,
        )
        if dialogo.exec() != QDialog.Accepted:
            return

        nome = dialogo.nome() or nome_sugerido
        descricao = dialogo.descricao()
        privado = dialogo.privado()
        chave_licenca = dialogo.licenca()
        tipo = "privado" if privado else "público"
        caminho = self._caminho
        self._terminal.info(f"Criando repositório {tipo} '{nome}' no GitHub...")
        self._bloquear_botoes(True)

        def _criar():
            api = GitHubAPI()
            if chave_licenca and not localizar_arquivo_licenca(caminho):
                modelo = api.obter_modelo_licenca(chave_licenca)
                if not modelo:
                    return None, "Não foi possível obter o texto oficial da licença."
                corpo_licenca = modelo.get("body", "")
                if not corpo_licenca.strip():
                    return None, "O GitHub retornou um modelo de licença vazio."
                try:
                    criar_arquivo_licenca(caminho, corpo_licenca)
                except (OSError, ValueError) as exc:
                    return None, f"Falha ao criar LICENSE: {exc}"

            if garantir_gitignore(caminho):
                log.info(
                    _ARQ,
                    "_acao_criar_repo",
                    ".gitignore padrão criado antes do primeiro commit",
                )
            versao = obter_versao_atual(caminho)
            if not versao:
                versao = gravar_versao(caminho, "v0.1.0")
            try:
                from COMPARTILHADO_.versionamento import criar_changelog_inicial

                criar_changelog_inicial(caminho)
            except Exception as exc:
                return None, f"Não consegui preparar CHANGELOG.md: {exc}"

            if not localizar_readme(caminho):
                nome_readme = metadados.get("nome") or nome
                corpo_readme = f"# {nome_readme}\n\n"
                corpo_readme += (
                    f"{descricao}\n" if descricao else "Projeto criado com hen IDE.\n"
                )
                try:
                    with open(
                        os.path.join(caminho, "README.md"),
                        "w",
                        encoding="utf-8",
                    ) as arquivo:
                        arquivo.write(corpo_readme)
                except OSError as exc:
                    return None, f"Não consegui criar README.md: {exc}"

            preparado, erro_preparo = self._garantir_git_local(caminho)
            if not preparado:
                return None, erro_preparo
            repositorio = api.criar_repositorio(
                nome,
                descricao=descricao,
                privado=privado,
            )
            if not isinstance(repositorio, dict):
                return None, (
                    "Falha ao criar o repositório no GitHub"
                    + (
                        f" (HTTP {api.ultimo_status_http})."
                        if api.ultimo_status_http else "."
                    )
                )
            clone_url = str(repositorio.get("clone_url", "")).strip()
            if not clone_url:
                return None, (
                    "O GitHub criou o repositório, mas não retornou uma URL de clone."
                )

            vinculo = self._git.definir_remoto(caminho, clone_url, token)
            if not vinculo.ok:
                return clone_url, (
                    "O repositório foi criado no GitHub, mas não consegui vincular "
                    f"o remote origin local: {vinculo.erro}"
                )
            cfg = config_github()
            self._git.configurar_usuario(
                cfg.nome or cfg.login,
                f"{cfg.login}@users.noreply.github.com",
            )

            if not self._git.tem_commit(caminho):
                r_commit = self._git.salvar_versao(
                    caminho,
                    f"{versao} — Projeto publicado",
                )
                if not r_commit.ok:
                    return clone_url, f"Falha no commit inicial: {r_commit.erro}"
            else:
                alterados, estado = self._git.arquivos_alterados_resultado(caminho)
                if not estado or not estado.ok:
                    erro = getattr(estado, "erro", "") or (
                        "Não consegui verificar as alterações locais."
                    )
                    return clone_url, erro
                if alterados:
                    r_commit = self._git.salvar_versao(
                        caminho,
                        f"{versao} — Projeto publicado",
                    )
                    if not r_commit.ok:
                        return clone_url, f"Falha no commit inicial: {r_commit.erro}"

            r_push = self._git.enviar_para_github(caminho, token)
            if not r_push.ok:
                return clone_url, f"Falha ao enviar o projeto: {r_push.erro}"
            config_github().adicionar_projeto_recente(nome, caminho, clone_url)
            return clone_url, ""

        def _concluido(resultado):
            self._bloquear_botoes(False)
            clone_url, erro = resultado or (None, "Erro desconhecido.")
            self._atualizar_estado_remoto()
            if erro:
                self._terminal.erro(erro)
                if clone_url:
                    self._terminal.aviso(
                        f"O repositório remoto foi criado: {clone_url}"
                    )
            else:
                self._terminal.ok(
                    f"Repositório criado, primeiro commit enviado: {clone_url}"
                )
                log.ok(_ARQ, "_acao_criar_repo", clone_url)
                self._atualizar_info()
            self._commits_pendentes_cache = None
            self._atualizar_historico_e_pendentes()

        p = _em_thread(_criar, _concluido, self)
        self._pontes.append(p)

    def _acao_sair_conta(self):
        if not HenPopup.confirmar(
            "Sair da conta",
            "Deseja sair da conta do GitHub?",
            informativo="O token local será removido.",
            parent=self,
        ):
            return
        from COMPARTILHADO_.UTILITARIOS.guia_token_github import (
            mostrar_guia_token_github,
        )
        mostrar_guia_token_github(
            parent=self,
            abrir_conta=self._cb_abrir_conta_token,
        )
        config_github().limpar_sessao()
        self._atualizar_estado_remoto()
        self._carregar_escopos_github()
        self._terminal.info("Sessão encerrada — faça login novamente")
        log.info(_ARQ, "_acao_sair_conta", "sessão encerrada")
        if self._cb_sair:
            self._cb_sair()

    def _abrir_guia_token(self):
        """Mostra o guia de token e permite seguir para o campo de troca."""
        from COMPARTILHADO_.UTILITARIOS.guia_token_github import (
            mostrar_guia_token_github,
        )
        mostrar_guia_token_github(
            parent=self,
            abrir_conta=self._cb_abrir_conta_token,
        )

    def _carregar_escopos_github(self):
        self._geracao_escopos_github += 1
        geracao = self._geracao_escopos_github
        token = config_github().token
        if not token:
            self._escopos_github_ativos = []
            self._gh_lbl_escopos.setText("Permissões do token: conta desconectada.")
            self._gh_lbl_escopos.setStyleSheet(
                "font-size:10px; color:#888; padding:2px 8px 8px 8px;"
            )
            self._atualizar_rotulo_conta_lateral()
            return

        self._escopos_github_ativos = None
        self._gh_lbl_escopos.setText("Consultando permissões do token no GitHub…")
        self._atualizar_rotulo_conta_lateral()

        def _buscar():
            api = GitHubAPI()
            usuario = api.buscar_usuario()
            acessos = config_github().acessos_token()
            return {
                "ok": isinstance(usuario, dict),
                "scopes": sorted(api.ultimo_scopes or []),
                "informados": api.ultimo_scopes is not None,
                "status": api.ultimo_status_http,
                "fine_grained": acessos["fine_grained"],
            }

        def _exibir(resultado):
            if geracao != self._geracao_escopos_github:
                return
            if not isinstance(resultado, dict) or not resultado.get("ok"):
                self._escopos_github_ativos = None
                status = (
                    resultado.get("status")
                    if isinstance(resultado, dict) else None
                )
                detalhe = f" (HTTP {status})" if status else ""
                self._gh_lbl_escopos.setText(
                    "Não consegui consultar as permissões do token" + detalhe + "."
                )
                self._gh_lbl_escopos.setStyleSheet(
                    "font-size:10px; color:#e5c07b; padding:2px 8px 8px 8px;"
                )
                self._atualizar_rotulo_conta_lateral()
                return
            if not resultado.get("informados"):
                self._escopos_github_ativos = None
                if resultado.get("fine_grained"):
                    texto = (
                        "Token fine-grained validado (HTTP 200); "
                        "o GitHub não publica X-OAuth-Scopes para este tipo. "
                        "A permissão será verificada ao executar cada ação."
                    )
                else:
                    texto = (
                        "Token validado (HTTP 200), mas o GitHub não informou "
                        "X-OAuth-Scopes. As permissões serão verificadas por ação."
                    )
                cor = "#fbbf24"
            else:
                escopos = {
                    str(escopo).strip()
                    for escopo in resultado.get("scopes", [])
                    if str(escopo).strip()
                }
                self._escopos_github_ativos = sorted(escopos)
                esperados = (
                    "repo",
                    "workflow",
                    "delete_repo",
                    "read:user",
                    "user:email",
                )
                estado = []
                for nome in esperados:
                    disponivel = nome in escopos
                    cor_item = "#4ade80" if disponivel else "#fbbf24"
                    status_item = "disponível" if disponivel else "ausente"
                    estado.append(
                        f'<span style="color:{cor_item}">'
                        f"{_html_escape(nome)}: {status_item}</span>"
                    )
                extras = sorted(escopos - set(esperados))
                estado.extend(
                    f'<span style="color:#4ade80">'
                    f"{_html_escape(nome)}: disponível</span>"
                    for nome in extras
                )
                texto = "Permissões do token — " + " · ".join(estado)
                cor = "#4ade80"
            self._gh_lbl_escopos.setText(texto)
            self._gh_lbl_escopos.setStyleSheet(
                f"font-size:10px; color:{cor}; padding:2px 8px 8px 8px;"
            )
            self._atualizar_rotulo_conta_lateral()

        ponte = _em_thread(_buscar, _exibir, self)
        self._pontes.append(ponte)

    def _acao_deletar_repo(self):
        token = config_github().token
        if not token:
            self._terminal.erro("Nenhuma sessão ativa — faça login primeiro")

            return

        url = self._url_origin()
        if not url:
            self._terminal.erro("Repositório remoto não encontrado")

            return

        if url.startswith("git@github.com:"):
            repo_path = url[len("git@github.com:"):].removesuffix(".git")
        else:
            parsed = urlparse(url)
            if parsed.hostname != "github.com":
                self._terminal.erro("O remoto não é um repositório do GitHub")
                return
            repo_path = parsed.path.strip("/").removesuffix(".git")

        if repo_path.count("/") != 1:
            self._terminal.erro("Endereço do repositório inválido")
            return
        if not HenPopup.confirmar(
            "Apagar repositório no GitHub",
            f"Apagar permanentemente <b>github.com/{repo_path}</b>?",
            informativo=(
                "Isto apaga o repositório remoto e remove o vínculo local. "
                "Os arquivos do projeto e o histórico Git local serão mantidos."
            ),
            parent=self,
        ):
            return

        proprietario, nome = repo_path.split("/", 1)
        self._terminal.aviso(f"Apagando repositório {repo_path}...")
        self._bloquear_botoes(True)

        def _apagar():
            try:
                sucesso = self._api.deletar_repositorio(proprietario, nome)
                return sucesso, self._api.ultimo_status_http, ""
            except Exception as exc:
                return False, self._api.ultimo_status_http, str(exc)

        def _concluido(resultado):
            self._bloquear_botoes(False)
            sucesso, status_http, erro_escopos = resultado or (False, None, "")
            if erro_escopos:
                self._terminal.erro(erro_escopos)
                if "permissões ausentes" in erro_escopos.casefold() or "escopos" in erro_escopos.casefold():
                    import re
                    correspondencia = re.search(
                        r"permissões ausentes(?: no token)?:\s*([^.]*)",
                        erro_escopos,
                        re.IGNORECASE,
                    )
                    faltantes = (
                        [item.strip() for item in correspondencia.group(1).split(",") if item.strip()]
                        if correspondencia
                        else ["delete_repo"]
                    )
                    from COMPARTILHADO_.UTILITARIOS.guia_token_github import (
                        mostrar_guia_token_github,
                    )
                    mostrar_guia_token_github(
                        parent=self,
                        escopos_ausentes=faltantes,
                        abrir_conta=self._cb_abrir_conta_token,
                    )
                else:
                    _popup_falha_git(
                        self, "Não foi possível validar o token", erro_escopos
                    )
                return
            if sucesso:
                self._terminal.ok(f"Repositório apagado no GitHub: {repo_path}")
                r_remoto = self._git.remover_remoto(self._caminho)
                self._atualizar_estado_remoto()
                log.ok(_ARQ, "_acao_deletar_repo", repo_path)
                if not r_remoto.ok:
                    mensagem = (
                        "O repositório foi apagado no GitHub, mas não foi possível "
                        f"remover o vínculo local: {r_remoto.erro}"
                    )
                    self._terminal.erro(mensagem)
                    _popup_falha_git(self, "Vínculo local não removido", mensagem)
            elif status_http == 403:
                mensagem = (
                    "O GitHub recusou a exclusão (403). "
                    "Saia da conta e entre novamente para autorizar "
                    "a permissão de apagar repositórios, e confirme que "
                    "essa conta é proprietária ou administradora do repositório."
                )
                self._terminal.erro(mensagem)
                _popup_falha_git(self, "Não foi possível apagar o repositório", mensagem)
            elif status_http == 404:
                mensagem = (
                    f"O GitHub não encontrou {repo_path} (404). Se você já o apagou "
                    "no site, ele já está ausente; não há nada para apagar novamente. "
                    "Se ele ainda aparece no site, confira a conta e o endereço remoto. "
                    "Você pode remover só o vínculo local; isso não apaga arquivos "
                    "nem histórico Git."
                )
                self._terminal.erro(mensagem)
                resp = HenPopup.escolher(
                    "Repositório não encontrado",
                    mensagem,
                    opcoes=["Remover vínculo local", "Manter vínculo"],
                    parent=self,
                )
                if resp == 0:
                    r_remoto = self._git.remover_remoto(self._caminho)
                    if r_remoto.ok:
                        self._terminal.ok(
                            "Vínculo local removido; arquivos e histórico Git mantidos."
                        )
                        self._atualizar_estado_remoto()
                    else:
                        erro = f"Falha ao remover o vínculo local: {r_remoto.erro}"
                        self._terminal.erro(erro)
                        _popup_falha_git(self, "Não foi possível desvincular", erro)
            else:
                mensagem = (
                    "Não foi possível apagar o repositório no GitHub. "
                    "Verifique sua conexão e sua permissão e tente novamente."
                )
                self._terminal.erro(mensagem)
                _popup_falha_git(self, "Falha ao apagar o repositório", mensagem)

        p = _em_thread(_apagar, _concluido, self)
        self._pontes.append(p)

    def _ao_trocar_aba(self, idx: int):
        self._atualizar_aba_por_indice(idx)

    def _atualizar_aba_atual(self):
        """Atualiza o conteúdo da aba principal que estiver aberta."""
        abas = getattr(self, "_abas_terminal", None)
        if abas is not None:
            self._atualizar_aba_por_indice(abas.currentIndex())

    def set_arquivo_ativo(self, caminho_arquivo: str):
        """
        Recebe do núcleo o arquivo ativo após uma troca de aba no editor.
        Atualiza o painel de histórico do arquivo.
        """
        self._arquivo_ativo = caminho_arquivo
        if _qobject_valido(self._painel_historico_arquivo):
            self._painel_historico_arquivo.set_arquivo_ativo(
                self._caminho, caminho_arquivo
            )

    def _atualizar_aba_por_indice(self, idx: int):
        if not self._caminho:

            return

        if idx == 0:
            self._carregar_tamanho_alteracoes()
            self._ao_historico()
        elif idx == 1:
            indice = (
                self._abas_alteracoes.currentIndex()
                if self._abas_alteracoes is not None else 0
            )
            self._atualizar_aba_alteracoes(indice)
        elif idx == 2:
            self._carregar_arquivos_bloqueados()
        elif idx == 3:
            indice = (
                self._abas_avancado.currentIndex()
                if self._abas_avancado is not None else 0
            )
            self._atualizar_aba_avancada(indice)

    def _atualizar_aba_alteracoes(self, indice: int):
        if not self._caminho:
            return
        if not self._git.eh_repositorio_git(self._caminho):
            if indice == 0:
                self._painel_status.mostrar_repositorio_nao_inicializado()
            else:
                self._painel_diferencas.mostrar_repositorio_nao_inicializado()
            return
        if indice == 0:
            self._painel_status.atualizar(self._caminho)
        else:
            self._painel_diferencas.atualizar(self._caminho)

    def _atualizar_aba_avancada(self, indice: int):
        if not self._caminho:
            return
        if not self._git.eh_repositorio_git(self._caminho):
            return
        if indice == 0:
            self._painel_ramificacoes.atualizar(self._caminho)
        elif indice == 1:
            self._painel_guardados.atualizar(self._caminho)
        elif indice == 2:
            self.set_arquivo_ativo(self._arquivo_ativo)

    def _ao_trocar_aba_alteracoes(self, indice: int):
        if self._abas_terminal is not None and self._abas_terminal.currentIndex() == 1:
            self._atualizar_aba_alteracoes(indice)

    def _ao_trocar_aba_avancado(self, indice: int):
        if self._abas_terminal is not None and self._abas_terminal.currentIndex() == 3:
            self._atualizar_aba_avancada(indice)

    def _ao_trocar_aba_github(self, indice: int):
        if indice == 0:
            self._carregar_escopos_github()
        elif indice == 2:
            self._carregar_commits_pendentes()

    @staticmethod
    def _bloqueios_dos_commits(commits: list[dict]) -> list[dict]:
        encontrados = {}
        for commit in commits:
            for item in commit.get("arquivos_bloqueados", []):
                caminho = str(item.get("caminho", "")).strip()
                if not caminho:
                    continue
                atual = encontrados.setdefault(
                    caminho, {
                        "caminho": caminho,
                        "motivos": [],
                        "tamanho_bytes": 0,
                        "eh_pasta": False,
                    }
                )
                for motivo in item.get("motivos", []):
                    if motivo not in atual["motivos"]:
                        atual["motivos"].append(motivo)
                atual["tamanho_bytes"] = max(
                    atual["tamanho_bytes"],
                    int(item.get("tamanho_bytes", 0) or 0),
                )
            for item in commit.get("arquivos_pesados", []):
                caminho = str(item.get("caminho", "")).strip()
                if not caminho:
                    continue
                atual = encontrados.setdefault(
                    caminho, {
                        "caminho": caminho,
                        "motivos": [],
                        "tamanho_bytes": 0,
                        "eh_pasta": False,
                    }
                )
                if "acima de 100 MB" not in atual["motivos"]:
                    atual["motivos"].append("acima de 100 MB")
                atual["tamanho_bytes"] = max(
                    atual["tamanho_bytes"],
                    int(item.get("tamanho_bytes", 0) or 0),
                )
            for item in commit.get("pastas_pesadas", []):
                caminho = str(item.get("caminho", "")).strip()
                if not caminho:
                    continue
                atual = encontrados.setdefault(
                    caminho, {
                        "caminho": caminho,
                        "motivos": [],
                        "tamanho_bytes": 0,
                        "eh_pasta": True,
                    }
                )
                atual["eh_pasta"] = True
                if "tamanho total da pasta" not in atual["motivos"]:
                    atual["motivos"].append("tamanho total da pasta")
                atual["tamanho_bytes"] = max(
                    atual["tamanho_bytes"],
                    int(item.get("tamanho_bytes", 0) or 0),
                )
            for caminho in commit.get("arquivos_ignorados", []):
                caminho = str(caminho or "").strip()
                if not caminho:
                    continue
                atual = encontrados.setdefault(
                    caminho, {
                        "caminho": caminho,
                        "motivos": [],
                        "tamanho_bytes": 0,
                        "eh_pasta": False,
                    }
                )
                if "Ignore Global" not in atual["motivos"]:
                    atual["motivos"].append("Ignore Global")
        return sorted(
            encontrados.values(),
            key=lambda item: item["caminho"].casefold(),
        )

    def _carregar_commits_pendentes(self, ao_concluir=None):
        if not self._caminho or self._painel_commits_pendentes is None:
            return
        if not self._git.eh_repositorio_git(self._caminho):
            self._commits_pendentes_cache = {
                "ok": True,
                "erro": "",
                "commits": [],
                "tamanho_total_bytes": 0,
                "arquivos_pesados": [],
                "arquivos_ignorados": [],
            }
            self._painel_commits_pendentes.definir_commits(
                [],
                possui_arquivo_pesado=False,
                tamanho_total_bytes=0,
                arquivos_bloqueados=[],
            )
            self._btn_enviar.setEnabled(False)
            if callable(ao_concluir):
                ao_concluir()
            return
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return

        caminho = self._caminho
        self._btn_enviar.setEnabled(False)
        self._painel_commits_pendentes.definir_carregando()

        def _buscar():
            return self._git.commits_pendentes(
                caminho,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            if self._caminho != caminho:
                return
            if not isinstance(resultado, dict) or not resultado.get("ok"):
                erro = (
                    resultado.get("erro")
                    if isinstance(resultado, dict)
                    else ""
                ) or "Não consegui consultar as versões pendentes."
                self._commits_pendentes_cache = None
                self._painel_commits_pendentes.definir_erro(erro)
                self._btn_enviar.setText("Enviar tudo para o GitHub")
                self._btn_enviar.setEnabled(False)
                if callable(ao_concluir):
                    ao_concluir()
                return

            self._commits_pendentes_cache = resultado
            commits = resultado.get("commits", [])
            total = int(resultado.get("tamanho_total_bytes", 0) or 0)
            bloqueios = self._bloqueios_dos_commits(commits)
            pesados = any(
                not item.get("eh_pasta")
                and int(item.get("tamanho_bytes", 0) or 0)
                >= LIMITE_ARQUIVO_GIT_GRANDE_BYTES
                for item in bloqueios
            )
            self._painel_commits_pendentes.definir_commits(
                commits,
                possui_arquivo_pesado=pesados,
                tamanho_total_bytes=total,
                arquivos_bloqueados=bloqueios,
            )
            quantidade_texto = (
                "versão" if len(commits) == 1 else "versões"
            )
            self._btn_enviar.setText(
                "Enviar tudo para o GitHub "
                f"({len(commits)} {quantidade_texto} · {_formatar_tamanho(total)})"
            )
            self._btn_enviar.setEnabled(
                bool(commits)
                and not pesados
                and bool(config_github().token)
                and self._verificar_remoto()
            )
            if callable(ao_concluir):
                ao_concluir()

        ponte = _em_thread(_buscar, _concluido, self)
        self._pontes.append(ponte)

    def _tratar_conflito_envio(self, resultado):
        tipo = getattr(resultado, "tipo", "")
        erro = getattr(resultado, "erro", "") or (
            "O Git não conseguiu sincronizar o histórico."
        )
        arquivos = getattr(resultado, "arquivos_conflito", []) or []
        if tipo != "conflito_sincronizacao":
            if self._painel_terminal_disponivel():
                self._terminal.erro(erro)
            _popup_falha_git(
                self,
                "Não foi possível limpar o conflito do Git",
                erro,
            )
            return

        lista = "\n".join(
            f"• {_html_escape(str(caminho))}"
            for caminho in arquivos[:15]
        )
        if len(arquivos) > 15:
            lista += f"\n• e mais {len(arquivos) - 15} arquivo(s)"
        mensagem = (
            "O GitHub e a versão local alteraram os mesmos arquivos. "
            "O rebase/merge pendente já foi abortado.\n\n"
            f"{lista or _html_escape(erro)}\n\n"
            "Escolha qual lado deve ser priorizado nos trechos conflitantes."
        )
        if self._painel_terminal_disponivel():
            self._terminal.aviso(
                "Conflito de sincronização abortado. Escolha como resolver."
            )
        escolha = HenPopup.escolher(
            "Conflito ao sincronizar o Git",
            mensagem,
            opcoes=[
                "Manter versão local",
                "Aceitar versão do GitHub",
                "Agora não",
            ],
            parent=self,
        )
        if escolha == 0:
            self._ao_resolver_conflito_envio(
                "local",
                getattr(resultado, "hash_versao", "") or "",
            )
        elif escolha == 1:
            self._ao_resolver_conflito_envio(
                "github",
                getattr(resultado, "hash_versao", "") or "",
            )

    def _ao_resolver_conflito_envio(
        self,
        preferencia: str,
        hash_versao: str = "",
    ):
        if not self._caminho:
            return
        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa")
            return
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        caminho = self._caminho
        self._bloquear_botoes(True)
        self._terminal.info(
            "Aplicando a escolha de conflito e tentando enviar..."
        )

        def _resolver():
            resultado = self._git.resolver_conflito_push(
                caminho,
                token,
                preferencia,
                hash_versao=hash_versao,
                cancel_event=evento,
            )
            if resultado and resultado.ok:
                try:
                    from COMPARTILHADO_.versionamento import registrar_push

                    registrar_push(caminho)
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_ao_resolver_conflito_envio",
                        "falha ao registrar o push no CHANGELOG",
                    )
            return resultado

        def _concluido(resultado):
            if not _cpp_is_valid(self):
                return
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            erro = getattr(resultado, "erro", "") or (
                "O Git não retornou detalhes do resultado."
            )
            if evento.is_set() or "operação cancelada" in erro.casefold():
                if self._painel_terminal_disponivel():
                    self._terminal.aviso("Resolução do conflito cancelada.")
                return
            if resultado and resultado.ok:
                if self._painel_terminal_disponivel():
                    self._terminal.ok(
                        "Sincronizado com o GitHub e enviado com sucesso."
                    )
                self.push_realizado.emit()
                log.ok(
                    _ARQ,
                    "_ao_resolver_conflito_envio",
                    "conflito resolvido e push concluído",
                )
                return
            if getattr(resultado, "tipo", "") == "conflito_sincronizacao":
                self._tratar_conflito_envio(resultado)
            else:
                if self._painel_terminal_disponivel():
                    self._terminal.erro(erro)
                _popup_falha_git(
                    self,
                    "Não foi possível concluir o envio",
                    erro,
                )
            log.erro(
                _ARQ,
                "_ao_resolver_conflito_envio",
                "resolução de conflito falhou",
                erro,
            )

        ponte = _em_thread(_resolver, _concluido, self)
        self._pontes.append(ponte)

    def _ao_enviar_ate(self, commit: dict, _checked=False):
        if not self._caminho:
            return
        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa")
            return
        hash_commit = str(commit.get("hash_completo", "")).strip()
        if not hash_commit:
            self._terminal.erro("Não encontrei o identificador desta versão.")
            return
        versao = commit.get("versao") or commit.get("mensagem") or hash_commit[:7]
        if not HenPopup.confirmar(
            "Enviar até esta versão",
            f"Enviar para o GitHub até {versao} ({hash_commit[:7]})?",
            informativo=(
                "Esta ação também envia todas as versões anteriores necessárias "
                "para manter o histórico contínuo."
            ),
            parent=self,
        ):
            return

        arquivos_grandes = [
            item
            for item in commit.get("arquivos_pesados", [])
            if int(item.get("tamanho_bytes", 0) or 0)
            >= LIMITE_ARQUIVO_GIT_GRANDE_BYTES
        ]
        if arquivos_grandes:
            nomes = ", ".join(
                f"{item.get('caminho', '')} "
                f"({int(item.get('tamanho_bytes', 0) or 0):,} bytes)"
                for item in arquivos_grandes
            )
            self._terminal.erro(
                "Envio bloqueado: arquivo(s) individual(is) atingem o limite "
                "de 100 MiB: "
                + nomes
            )
            return
        commits_selecionados = []
        for item_commit in (
            self._commits_pendentes_cache or {}
        ).get("commits", []):
            commits_selecionados.append(item_commit)
            if item_commit.get("hash_completo") == hash_commit:
                break
        arquivos_ignorados = sorted({
            str(caminho).strip()
            for item_commit in commits_selecionados
            for caminho in item_commit.get("arquivos_ignorados", [])
            if str(caminho).strip()
        })
        if arquivos_ignorados:
            nomes = ", ".join(arquivos_ignorados[:8])
            self._terminal.aviso(
                "Aviso: os commits pendentes contêm arquivos listados no "
                f".gitignore / Ignore Global: {nomes}"
            )

        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._bloquear_botoes(True)
        self._terminal.info(f"Enviando versões até {hash_commit[:7]}...")

        def _enviar():
            resultado = self._git.enviar_ate_versao(
                caminho,
                token,
                hash_commit,
                cancel_event=evento,
            )
            if resultado and resultado.ok:
                from COMPARTILHADO_.versionamento import registrar_push

                registrar_push(caminho)
            return resultado

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            if resultado and resultado.ok:
                self._terminal.ok(
                    resultado.saida
                    if getattr(resultado, "sincronizado", False)
                    else "Envio seletivo concluído"
                )
                self.push_realizado.emit()
            else:
                erro = getattr(resultado, "erro", "") or (
                    "Não foi possível enviar esta versão."
                )
                if getattr(resultado, "tipo", "") in {
                    "conflito_sincronizacao",
                    "falha_abortar_sincronizacao",
                }:
                    self._tratar_conflito_envio(resultado)
                elif "Ignore Global" in erro or "ignorados" in erro:
                    self._terminal.erro(erro)
                    self._commits_pendentes_cache = None
                    if self._aba_github is not None:
                        self._aba_github.setCurrentIndex(2)
                    self._carregar_commits_pendentes()
                elif "Operação cancelada" not in erro:
                    self._terminal.erro(f"Falha ao enviar: {erro}")
                    if "envio bloqueado" in erro.casefold():
                        self._commits_pendentes_cache = None
                        if self._aba_github is not None:
                            self._aba_github.setCurrentIndex(2)
                        self._carregar_commits_pendentes()
                log.erro(_ARQ, "_ao_enviar_ate", "push seletivo falhou", erro)

        ponte = _em_thread(_enviar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_desfazer_ultimo_commit(self, _checked=False):
        if not self._caminho:
            return
        cache = self._commits_pendentes_cache or {}
        commits = cache.get("commits", [])
        if not commits or not any(
            commit.get("arquivos_pesados") for commit in commits
        ):
            self._terminal.aviso(
                "Não há versão pendente com arquivo acima de 100 MB."
            )
            return
        if not HenPopup.confirmar(
            "Desfazer último commit local",
            "Remover o commit mais recente, mantendo os arquivos e as alterações preparados?",
            informativo=(
                "Esta ação executa um reset suave somente no Git local. "
                "Nenhum arquivo do projeto será apagado."
            ),
            parent=self,
        ):
            return

        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._bloquear_botoes(True)

        def _desfazer():
            return self._git.reset_soft_ultimo_commit(
                caminho,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            if resultado and resultado.ok:
                self._terminal.ok(
                    "Último commit removido; os arquivos e alterações foram mantidos."
                )
                self._ao_historico()
                self._carregar_commits_pendentes()
            else:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui desfazer o último commit."
                )
                self._terminal.erro(erro)

        ponte = _em_thread(_desfazer, _concluido, self)
        self._pontes.append(ponte)

    def _ao_limpar_bloqueados_cache_git(self, _checked=False):
        if not self._caminho:
            self._painel_ignore_global.mostrar_resultado_limpeza(
                "Abra um projeto Git para limpar os arquivos bloqueados.",
                erro=True,
            )
            return
        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info("Limpando do índice os arquivos bloqueados...")
        self._bloquear_botoes(True)

        def _limpar():
            return self._git.limpar_cache_gitignore(
                caminho,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            if not resultado or not resultado.ok:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui limpar os arquivos bloqueados."
                )
                self._painel_ignore_global.mostrar_resultado_limpeza(
                    erro, erro=True
                )
                self._terminal.erro(erro)
                return
            arquivos = [
                linha for linha in (resultado.saida or "").splitlines() if linha
            ]
            if arquivos:
                mensagem = (
                    f"{len(arquivos)} arquivo(s) removido(s) do índice Git. "
                    "Os arquivos continuam no disco; faça um commit para registrar."
                )
                self._terminal.ok(mensagem)
            else:
                mensagem = "Nenhum arquivo rastreado corresponde às regras de ignore."
                self._terminal.ok(mensagem)
            self._painel_ignore_global.mostrar_resultado_limpeza(mensagem)
            if self._caminho == caminho:
                self._painel_status.atualizar(caminho)

        ponte = _em_thread(_limpar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_limpar_historico_bloqueado(self, _checked=False):
        if not self._caminho:
            return
        cache = self._commits_pendentes_cache or {}
        bloqueios = self._bloqueios_dos_commits(cache.get("commits", []))
        caminhos = [item["caminho"] for item in bloqueios]
        if not caminhos:
            self._terminal.aviso("Não há arquivos bloqueados no histórico pendente.")
            self._carregar_commits_pendentes()
            return

        lista = "\n".join(f"• {caminho}" for caminho in caminhos[:10])
        if len(caminhos) > 10:
            lista += f"\n• e mais {len(caminhos) - 10} caminho(s)"
        if not HenPopup.confirmar(
            "Limpar histórico preso e destravar envio",
            "Reescrever o histórico Git local para retirar os caminhos bloqueados?",
            informativo=(
                f"{lista}\n\n"
                "Com base remota disponível, os commits locais serão consolidados "
                "nessa base. Sem commit remoto, será criado um novo commit inicial. "
                "Os caminhos bloqueados sairão do índice, os arquivos continuarão "
                "no disco e o GitHub não será alterado."
            ),
            parent=self,
        ):
            return

        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._bloquear_botoes(True)
        self._terminal.aviso("Limpando o histórico local bloqueado...")

        def _limpar():
            return self._git.limpar_historico_bloqueado(
                caminho,
                caminhos,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            if self._caminho != caminho:
                return
            if not resultado or not resultado.ok:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui limpar o histórico bloqueado."
                )
                self._terminal.erro(erro)
                self._carregar_commits_pendentes()
                return
            self._terminal.ok(resultado.saida)
            self._commits_pendentes_cache = None
            self._atualizar_info()
            self._atualizar_estado_remoto()
            self._painel_status.atualizar(caminho)
            self._painel_diferencas.atualizar(caminho)
            self._carregar_commits_pendentes(
                ao_concluir=lambda: self._carregar_arquivos_bloqueados(
                    ao_concluir=self._ao_historico
                )
            )

        ponte = _em_thread(_limpar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_apagar_git_local(self, _checked=False):
        if not self._caminho:
            return
        if not HenPopup.confirmar(
            "Apagar Git local (resetar)",
            "Apagar todo o histórico Git deste projeto no computador?",
            informativo=(
                "Isso remove commits, ramificações, etiquetas, itens guardados e "
                "configurações locais do Git. Todos os arquivos do projeto ficam "
                "no disco. O repositório no GitHub não será alterado."
            ),
            parent=self,
        ):
            return

        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._bloquear_botoes(True)
        self._terminal.aviso("Apagando os metadados Git locais...")

        def _apagar():
            return self._git.apagar_git_local(caminho)

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            if self._caminho != caminho:
                return
            if not resultado or not resultado.ok:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui apagar o Git local."
                )
                self._terminal.erro(erro)
                return
            self._commits_pendentes_cache = None
            self._terminal.ok(resultado.saida)
            self._lbl_info.setText("Git local apagado; os arquivos foram mantidos.")
            self._atualizar_estado_remoto()
            self._painel_commits_pendentes.definir_erro(
                "O Git local foi apagado. O GitHub não foi alterado."
            )
            self._btn_enviar.setEnabled(False)
            self._btn_atualizar.setEnabled(False)
            self._btn_historico.setEnabled(False)
            self._btn_apagar_git_local.setEnabled(False)
            layout = self._painel_historico_inline.layout()
            while layout.count():
                item = layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            layout.addWidget(_descricao_painel(
                "O histórico Git foi apagado. Os arquivos do projeto continuam no disco."
            ))

        ponte = _em_thread(_apagar, _concluido, self)
        self._pontes.append(ponte)

    def _carregar_arquivos_bloqueados(self, ao_concluir=None):
        if not self._caminho or self._painel_arquivos_bloqueados is None:
            return
        if not self._git.eh_repositorio_git(self._caminho):
            self._painel_arquivos_bloqueados.definir_erro(
                "Repositório ainda não inicializado."
            )
            if callable(ao_concluir):
                ao_concluir()
            return
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        caminho = self._caminho
        self._painel_arquivos_bloqueados.definir_carregando()

        def _buscar():
            return self._git.arquivos_bloqueados(
                caminho,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            if self._caminho != caminho:
                return
            if not isinstance(resultado, dict) or not resultado.get("ok"):
                erro = (
                    resultado.get("erro")
                    if isinstance(resultado, dict)
                    else ""
                ) or "Não consegui listar os arquivos bloqueados."
                self._painel_arquivos_bloqueados.definir_erro(erro)
                self._terminal.erro(erro)
                if callable(ao_concluir):
                    ao_concluir()
                return
            self._painel_arquivos_bloqueados.definir_arquivos(
                resultado.get("arquivos", [])
            )
            if callable(ao_concluir):
                ao_concluir()

        ponte = _em_thread(_buscar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_remover_bloqueado_indice(self, arquivo: dict):
        if not self._caminho:
            return
        caminho = self._caminho
        relativo = str(arquivo.get("caminho", ""))
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info(f"Removendo {relativo} do índice Git...")

        def _remover():
            return self._git.remover_do_indice(
                caminho,
                relativo,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            if self._caminho != caminho:
                return
            if not resultado or not resultado.ok:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui remover o caminho do índice."
                )
                self._terminal.erro(erro)
                return
            self._terminal.ok(
                f"{relativo} removido do índice Git; o conteúdo continua no disco."
            )
            self._painel_status.atualizar(caminho)
            self._carregar_arquivos_bloqueados()
            if (
                self._painel_commits_pendentes is not None
                and self._aba_github is not None
                and self._aba_github.currentIndex() == 2
            ):
                self._commits_pendentes_cache = None
                self._carregar_commits_pendentes()

        ponte = _em_thread(_remover, _concluido, self)
        self._pontes.append(ponte)

    def _ao_purgar_bloqueado_pendente(self, arquivo: dict):
        if not self._caminho:
            return
        caminho = self._caminho
        relativo = str(arquivo.get("caminho", ""))
        commits = arquivo.get("commits_pendentes", [])
        versoes = ", ".join(
            item.get("rotulo") or item.get("hash_curto", "")
            for item in commits
        ) or "commits locais pendentes"
        if not HenPopup.confirmar(
            "Purgar commits locais pendentes",
            f"Remover {relativo} dos commits locais que incluem {versoes}?",
            informativo=(
                "Isso reescreve todos os commits locais ainda não enviados, "
                "consolidando suas alterações na base remota e removendo este "
                "caminho do índice. O GitHub não será alterado e os arquivos "
                "atuais continuarão no disco."
            ),
            parent=self,
        ):
            return

        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.aviso(
            f"Consolidando commits locais e mantendo {relativo} no disco..."
        )

        def _purgar():
            return self._git.purgar_commit_pendente(
                caminho,
                relativo,
                cancel_event=evento,
            )

        def _concluido(resultado):
            self._finalizar_cancelamento_git(evento)
            if self._caminho != caminho:
                return
            if not resultado or not resultado.ok:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui purgar o caminho do histórico pendente."
                )
                if getattr(resultado, "saida", ""):
                    self._terminal.aviso(resultado.saida)
                self._terminal.erro(erro)
                self._carregar_arquivos_bloqueados()
                return
            self._terminal.ok(resultado.saida)
            self._atualizar_info()
            self._atualizar_aba_atual()
            self._atualizar_rotulo_botao_salvar()
            self._carregar_tamanho_alteracoes()
            self._ao_historico()

        ponte = _em_thread(_purgar, _concluido, self)
        self._pontes.append(ponte)

    def _alterar_regra_ignore_global(self, arquivo: dict, adicionar: bool):
        caminho = str(arquivo.get("caminho", ""))
        gerenciador = ignore_global_git()
        try:
            if adicionar:
                regra = gerenciador.adicionar_caminho(
                    caminho,
                    pasta=bool(arquivo.get("eh_pasta")),
                )
                mensagem = f"Regra {regra} adicionada ao Ignore Global."
            else:
                regra = str(arquivo.get("regra_global", "")).strip()
                if not regra or not gerenciador.remover_regra(regra):
                    self._terminal.aviso(
                        "Não encontrei a regra exata deste caminho no Ignore Global."
                    )
                    return
                mensagem = f"Regra {regra} removida do Ignore Global."
            _arquivo, aviso = gerenciador.arquivo_para_git(self._git._cmd_git())
            if aviso:
                self._terminal.aviso(
                    f"{mensagem} Porém o Git não aplicou a regra: {aviso}"
                )
            else:
                self._terminal.ok(mensagem)
            self._painel_ignore_global.recarregar_regras()
            self._carregar_arquivos_bloqueados()
        except (OSError, RuntimeError, ValueError) as exc:
            self._terminal.erro(f"Não consegui atualizar o Ignore Global: {exc}")

    def _ao_adicionar_bloqueado_ignore_global(self, arquivo: dict):
        self._alterar_regra_ignore_global(arquivo, adicionar=True)

    def _ao_remover_bloqueado_ignore_global(self, arquivo: dict):
        self._alterar_regra_ignore_global(arquivo, adicionar=False)

    def _iniciar_cancelamento_git(self):
        """Cria o evento de interrupção compartilhado com o subprocesso Git."""
        try:
            if self._evento_cancelamento_git is not None:
                if not self._evento_cancelamento_git.is_set():
                    self._terminal.aviso(
                        "Uma operação Git já está em andamento."
                    )
                    return None
                self._terminal.aviso(
                    "A operação anterior ainda está sendo encerrada."
                )
                return None

            evento = threading.Event()
            self._evento_cancelamento_git = evento
            self._operacao_em_andamento = True
            try:
                self._cursor_operacao_original = self.cursor()
                self.setCursor(Qt.WaitCursor)
                self._cursor_operacao_definido = True
            except RuntimeError:
                self._cursor_operacao_original = None
            self._terminal.mostrar_cancelar(
                lambda evento=evento: self._cancelar_operacao_git(evento)
            )
            return evento
        except Exception:
            evento = self._evento_cancelamento_git
            if evento is not None:
                self._evento_cancelamento_git = None
            self._operacao_em_andamento = False
            self._restaurar_cursor_operacao_git()
            return None

    def _cancelar_operacao_git(self, evento):
        if evento is not self._evento_cancelamento_git:
            return
        evento.set()
        self._terminal.aviso(
            "Cancelamento solicitado. O Git será interrompido com segurança."
        )
        try:
            self._terminal.limpar_cancelar()
        except Exception:
            pass
        # Botões e cursor continuam bloqueados até o worker confirmar que
        # o subprocesso terminou e o callback final de operação for entregue.

    def _finalizar_cancelamento_git(self, evento):
        if evento is not self._evento_cancelamento_git:
            return
        self._evento_cancelamento_git = None
        try:
            self._terminal.limpar_cancelar()
        except Exception:
            pass
        finally:
            self._operacao_em_andamento = False
            try:
                self._bloquear_botoes(False)
            finally:
                self._restaurar_cursor_operacao_git()

    def _restaurar_cursor_operacao_git(self):
        cursor = self._cursor_operacao_original
        self._cursor_operacao_original = None
        if not self._cursor_operacao_definido:
            return
        self._cursor_operacao_definido = False
        try:
            if cursor is not None:
                self.setCursor(cursor)
            else:
                self.unsetCursor()
        except Exception:
            pass

    def _atualizar_rotulo_botao_salvar(self, *_args):
        try:
            if not _cpp_is_valid(self._btn_salvar):
                return
            proxima = obter_proxima_versao(
                self._caminho,
                consultar_git=False,
            )
            self._proxima_versao_commit = proxima
            self._btn_salvar.setText(
                formatar_rotulo_botao_salvar(
                    proxima,
                    self._tamanho_alteracoes_bytes,
                )
            )
        except RuntimeError:
            return

    def _reconciliar_versao_git(self, caminho: str) -> None:
        """Reconcilia tags/commits em worker para não bloquear a interface."""
        if not caminho or self._caminho_versao_em_calculo == caminho:
            return
        self._caminho_versao_em_calculo = caminho

        def _buscar():
            return obter_versao_atual(caminho)

        def _concluido(_versao):
            if self._caminho_versao_em_calculo == caminho:
                self._caminho_versao_em_calculo = ""
            if self._caminho == caminho:
                self._atualizar_rotulo_botao_salvar()

        ponte = _em_thread(_buscar, _concluido, self)
        self._pontes.append(ponte)

    def _carregar_tamanho_alteracoes(self):
        caminho = self._caminho
        if not caminho or self._caminho_tamanho_em_calculo == caminho:
            return
        if not self._git.eh_repositorio_git(caminho):
            self._tamanho_alteracoes_bytes = 0
            self._caminho_tamanho_em_calculo = ""
            self._atualizar_rotulo_botao_salvar()
            return
        self._caminho_tamanho_em_calculo = caminho

        def _buscar():
            return self._git.tamanho_alteracoes_pendentes(caminho)

        def _concluido(resultado):
            if self._caminho_tamanho_em_calculo == caminho:
                self._caminho_tamanho_em_calculo = ""
            if self._caminho != caminho:
                return
            try:
                tamanho, estado = resultado
            except (TypeError, ValueError):
                tamanho, estado = 0, None
            if not estado or not estado.ok:
                erro = getattr(estado, "erro", "") or (
                    "não foi possível calcular o tamanho"
                )
                self._btn_salvar.setToolTip(
                    "Salva um ponto de restauração local do projeto.\n"
                    "Não envia nada para a internet.\n"
                    f"Estimativa indisponível: {erro}"
                )
                return
            self._tamanho_alteracoes_bytes = max(0, int(tamanho or 0))
            self._btn_salvar.setToolTip(
                "Salva um ponto de restauração local do projeto.\n"
                "Não envia nada para a internet."
            )
            self._atualizar_rotulo_botao_salvar()

        ponte = _em_thread(_buscar, _concluido, self)
        self._pontes.append(ponte)

    def _url_origin(self) -> str:
        caminho = self._caminho
        if not caminho or not self._git.eh_repositorio_git(caminho):
            return ""
        resultado = self._git._executar(
            ["remote", "get-url", "origin"],
            caminho,
        )
        return resultado.saida.strip() if resultado.ok else ""

    def _verificar_remoto(self) -> bool:
        return bool(self._url_origin())

    def _atualizar_acoes_repositorio(self, tem_remoto: bool) -> None:
        if _qobject_valido(getattr(self, "_lbl_projeto", None)):
            self._lbl_projeto.setEnabled(bool(self._caminho))
        if not tem_remoto:
            if _qobject_valido(getattr(self, "_lbl_projeto", None)):
                self._lbl_projeto.setText("Nenhum repositório ▾")

    def _garantir_git_local(self, caminho: str) -> tuple[bool, str]:
        if self._git.eh_repositorio_git(caminho):
            return True, ""
        if self._git.tem_git(caminho):
            return False, (
                "A pasta contém um marcador .git inválido ou não suportado. "
                "Não alterei esses metadados."
            )
        resultado = self._git.inicializar(caminho)
        if not resultado.ok:
            return False, f"Não consegui inicializar o Git local: {resultado.erro}"
        if not self._git.eh_repositorio_git(caminho):
            return False, "O Git não criou uma pasta .git válida."
        return True, ""

    def _atualizar_estado_remoto(self):
        """
        Atualiza indicadores de conexão no painel GitHub do terminal central.
        """
        if not _qobject_valido(self):
            return False

        cfg   = config_github()
        login = cfg.login or ""
        url_origin = self._url_origin()
        tem_remoto = bool(url_origin)
        botao_apagar = getattr(self, "_btn_apagar_git_local", None)
        if _qobject_valido(botao_apagar):
            botao_apagar.setEnabled(
                bool(
                    self._caminho
                    and self._git.eh_repositorio_git(self._caminho)
                )
            )
        rotulo_projeto = getattr(self, "_lbl_projeto", None)
        if _qobject_valido(rotulo_projeto):
            rotulo_projeto.setText(
                f"{formatar_rotulo_repositorio(url_origin)} ▾"
            )
            rotulo_projeto.setToolTip(
                url_origin or "Nenhum remote origin configurado."
            )
        self._atualizar_acoes_repositorio(tem_remoto)

        lbl_usuario = getattr(self, "_gh_lbl_usuario", None)
        if _qobject_valido(lbl_usuario):
            lbl_usuario.setText(f"@{login}" if login else "não logado")
        lbl_estado = getattr(self, "_gh_lbl_estado", None)
        lbl_repo_url = getattr(self, "_gh_lbl_repo_url", None)
        botao_enviar = getattr(self, "_btn_enviar", None)
        botao_atualizar = getattr(self, "_btn_atualizar", None)
        if tem_remoto:
            if _qobject_valido(lbl_estado):
                lbl_estado.setText("conectado ao GitHub")
                lbl_estado.setStyleSheet(
                    "font-size:10px; color:#4ec994; padding:2px 8px 8px 8px;"
                )
            if _qobject_valido(botao_enviar):
                botao_enviar.setEnabled(False)
            if _qobject_valido(botao_atualizar):
                botao_atualizar.setEnabled(bool(cfg.token))
            url_limpa = re.sub(r"https://[^@]+@", "https://", url_origin)
            if _qobject_valido(lbl_repo_url):
                lbl_repo_url.setText(url_limpa)
        else:
            if _qobject_valido(lbl_estado):
                lbl_estado.setText("sem repositório remoto")
                lbl_estado.setStyleSheet(
                    "font-size:10px; color:#e06c75; padding:2px 8px 8px 8px;"
                )
            if _qobject_valido(botao_enviar):
                botao_enviar.setEnabled(False)
            if _qobject_valido(botao_atualizar):
                botao_atualizar.setEnabled(False)
            if _qobject_valido(lbl_repo_url):
                lbl_repo_url.setText("Nenhum repositório")
        self._atualizar_rotulo_conta_lateral(url_origin=url_origin)
        return tem_remoto

    def _repositorio_completo(self) -> str:
        return extrair_repositorio_github(self._url_origin())

    def _atualizar_rotulo_conta_lateral(
        self,
        url_origin: str | None = None,
    ) -> None:
        if not _qobject_valido(self):
            return
        lbl_conta = getattr(self, "_lbl_conta_lateral", None)
        if not _qobject_valido(lbl_conta):
            return
        cfg = config_github()
        logado = cfg.esta_logado()
        login = str(cfg.login or "").strip() if logado else ""
        lbl_conta.setText(formatar_rotulo_conta(logado, login))
        if logado:
            cor = tema_global().cor("interface.botao_padrao_texto", VERDE)
        else:
            cor = tema_global().cor(
                "interface.texto_fraco",
                COR_GIT_TEXTO_NEUTRO,
            )
        fundo = tema_global().cor("interface.fundo_painel", "#0d0d0d")
        lbl_conta.setStyleSheet(
            f"font-size:10px; font-weight:bold; color:{cor}; "
            f"padding:0 8px 4px 8px; background:{fundo};"
        )
        lbl_conta.setToolTip(
            formatar_tooltip_conta(
                logado,
                login,
                self._escopos_github_ativos,
                extrair_repositorio_github(
                    self._url_origin() if url_origin is None else url_origin
                ),
            )
        )

    def atualizar_conta(self):
        """Atualiza a conta exibida sem alterar o remoto da pasta."""
        self._atualizar_estado_remoto()
        self._carregar_escopos_github()

    def montar_painel_terminal(self) -> "QWidget":
        """
        Retorna o widget completo da aba Git no terminal central,
        com layout lado a lado: GIT LOCAL (esq) | GITHUB (dir).

        Chamado por GitUIProjeto antes de entregar a aba ao GitHost.
        Pode ser chamado apenas uma vez — retorna o mesmo widget em
        chamadas subsequentes.
        """
        painel_existente = getattr(self, "_painel_terminal", None)
        if painel_existente is not None:
            if _qobject_valido(painel_existente):
                return painel_existente
            self._painel_terminal = None
            self._painel_terminal_destruido = True
        if self._painel_terminal_destruido:
            raise RuntimeError(
                "A tela do projeto deve ser recriada antes de montar a aba Git."
            )

        def _sep_v():
            s = QWidget()
            s.setFixedHeight(1)
            s.setStyleSheet("background:#1a1a1a;")
            return s

        def _cab_secao(texto: str) -> QWidget:
            w = QWidget()
            w.setStyleSheet("background:#0a0a0a;")
            lay = QHBoxLayout(w)
            lay.setContentsMargins(8, 5, 8, 5)
            lbl = QLabel(texto)
            lbl.setStyleSheet(
                "font-size:10px; font-weight:bold; color:#444;"
                " letter-spacing:1px; background:transparent;"
            )
            lay.addWidget(lbl)
            lay.addStretch()
            return w

        raiz = QWidget()
        raiz.setStyleSheet("background:#0d0d0d;")
        lay_raiz = QHBoxLayout(raiz)
        lay_raiz.setContentsMargins(0, 0, 0, 0)
        lay_raiz.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet(
            "QSplitter::handle { background:#1a1a1a; width:2px; }"
        )

        # ══════════════════════════════════════════════════════════════
        # LADO ESQUERDO — GIT LOCAL
        # ══════════════════════════════════════════════════════════════
        lado_git = QWidget()
        lado_git.setStyleSheet("background:#0d0d0d;")
        lay_git = QVBoxLayout(lado_git)
        lay_git.setContentsMargins(0, 0, 0, 0)
        lay_git.setSpacing(0)

        lay_git.addWidget(_cab_secao("GIT LOCAL (Seu Computador)"))
        lay_git.addWidget(_sep_v())

        # Abas principais: ações locais em linguagem direta e agrupadas por tarefa.
        abas = QTabWidget()
        abas.setStyleSheet("""
            QTabWidget::pane  { border:none; background:#0d0d0d; }
            QTabBar::tab {
                background:#0a0a0a; color:#555;
                padding:4px 10px; font-size:10px;
                border:none; border-right:1px solid #1a1a1a;
            }
            QTabBar::tab:selected { color:#c9d1d9; background:#0d0d0d; }
            QTabBar::tab:hover    { color:#c9d1d9; }
        """)

        # Aba 0 — Salvar e consultar versões no mesmo espaço.
        painel_salvar = QWidget()
        painel_salvar.setStyleSheet("background:#0d0d0d;")
        lay_salvar = QVBoxLayout(painel_salvar)
        lay_salvar.setContentsMargins(8, 8, 8, 8)
        lay_salvar.setSpacing(4)
        linha_historico = QHBoxLayout()
        linha_historico.setSpacing(6)
        lbl_historico = QLabel("Versões")
        lbl_historico.setStyleSheet(
            "font-size:10px; font-weight:bold; color:#777;"
        )
        linha_historico.addWidget(lbl_historico)
        linha_historico.addStretch(1)
        self._btn_historico.setText("Atualizar")
        self._btn_historico.setFixedHeight(24)
        linha_historico.addWidget(self._btn_historico)
        linha_historico.addWidget(self._btn_apagar_git_local)
        lay_salvar.addLayout(linha_historico)
        lay_salvar.addWidget(self._painel_historico_inline, 1)
        lay_salvar.addWidget(_descricao_painel(
            "Crie um ponto de restauração local. Isso não envia nada ao GitHub."
        ))
        linha_salvar = QHBoxLayout()
        linha_salvar.setSpacing(6)
        linha_salvar.addWidget(self._entrada_mensagem_commit, 1)
        linha_salvar.addWidget(self._btn_salvar)
        lay_salvar.addLayout(linha_salvar)

        # Aba 1 — Alterações: mantém os painéis de arquivos e diferenças
        # acessíveis sem espalhá-los na barra principal.
        abas_alteracoes = QTabWidget()
        abas_alteracoes.setStyleSheet(abas.styleSheet())
        self._abas_alteracoes = abas_alteracoes
        pagina_arquivos = QWidget()
        lay_arquivos = QVBoxLayout(pagina_arquivos)
        lay_arquivos.setContentsMargins(8, 8, 8, 8)
        lay_arquivos.setSpacing(4)
        lay_arquivos.addWidget(_descricao_painel(
            "Confira arquivos novos, removidos ou modificados antes de salvar uma versão."
        ))
        lay_arquivos.addWidget(self._painel_status, 1)
        pagina_diferencas = QWidget()
        lay_diferencas = QVBoxLayout(pagina_diferencas)
        lay_diferencas.setContentsMargins(8, 8, 8, 8)
        lay_diferencas.setSpacing(4)
        lay_diferencas.addWidget(_descricao_painel(
            "Compare o conteúdo alterado nos arquivos do projeto."
        ))
        lay_diferencas.addWidget(self._painel_diferencas, 1)
        abas_alteracoes.addTab(pagina_arquivos, "Arquivos")
        abas_alteracoes.addTab(pagina_diferencas, "Diferenças")
        abas_alteracoes.setTabToolTip(0, "Lista arquivos com alterações locais.")
        abas_alteracoes.setTabToolTip(1, "Mostra o conteúdo que mudou.")

        # Aba 2 — Ignore Global reúne regras e caminhos já presos no Git.
        self._painel_ignore_completo = QWidget()
        lay_ignore_completo = QVBoxLayout(self._painel_ignore_completo)
        lay_ignore_completo.setContentsMargins(8, 8, 8, 8)
        lay_ignore_completo.setSpacing(4)
        lay_ignore_completo.addWidget(_descricao_painel(
            "Gerencie regras para todos os projetos e retire do índice arquivos já rastreados."
        ))
        divisor_ignore = QSplitter(Qt.Vertical)
        divisor_ignore.setStyleSheet(
            "QSplitter::handle { background:#252525; height:3px; }"
        )
        divisor_ignore.addWidget(self._painel_ignore_global)
        painel_itens_presos = QWidget()
        lay_itens_presos = QVBoxLayout(painel_itens_presos)
        lay_itens_presos.setContentsMargins(0, 0, 0, 0)
        lay_itens_presos.setSpacing(4)
        lay_itens_presos.addWidget(_descricao_painel(
            "Arquivos e pastas que ainda aparecem no índice ou em versões locais pendentes."
        ))
        lay_itens_presos.addWidget(self._painel_arquivos_bloqueados, 1)
        divisor_ignore.addWidget(painel_itens_presos)
        divisor_ignore.setSizes([180, 300])
        lay_ignore_completo.addWidget(divisor_ignore, 1)

        # Aba 3 — Mais / Avançado agrupa recursos técnicos menos usados.
        abas_avancado = QTabWidget()
        abas_avancado.setStyleSheet(abas.styleSheet())
        self._abas_avancado = abas_avancado

        def _pagina_avancada(descricao: str, painel: QWidget) -> QWidget:
            pagina = QWidget()
            layout = QVBoxLayout(pagina)
            layout.setContentsMargins(8, 8, 8, 8)
            layout.setSpacing(4)
            layout.addWidget(_descricao_painel(descricao))
            layout.addWidget(painel, 1)
            return pagina

        abas_avancado.addTab(
            _pagina_avancada(
                "Ramificações permitem manter linhas de trabalho separadas.",
                self._painel_ramificacoes,
            ),
            "Ramificações (Branches)",
        )
        abas_avancado.addTab(
            _pagina_avancada(
                "Rascunhos guardados preservam alterações sem criar uma versão.",
                self._painel_guardados,
            ),
            "Rascunhos Guardados (Stash)",
        )
        abas_avancado.addTab(
            _pagina_avancada(
                "Veja as versões anteriores do arquivo aberto no editor.",
                self._painel_historico_arquivo,
            ),
            "Histórico de Arquivo",
        )
        abas_avancado.setTabToolTip(
            0, "Abre e organiza linhas de trabalho do projeto."
        )
        abas_avancado.setTabToolTip(
            1, "Guarda alterações temporariamente para recuperá-las depois."
        )
        abas_avancado.setTabToolTip(
            2, "Consulta o histórico do arquivo selecionado no editor."
        )
        painel_avancado = QWidget()
        lay_avancado = QVBoxLayout(painel_avancado)
        lay_avancado.setContentsMargins(0, 0, 0, 0)
        lay_avancado.setSpacing(4)
        lay_avancado.addWidget(_descricao_painel(
            "Recursos menos usados ficam agrupados aqui para manter a navegação principal simples."
        ))
        lay_avancado.addWidget(abas_avancado, 1)

        abas.addTab(painel_salvar,                  "Salvar")
        abas.addTab(abas_alteracoes, "Alterações")
        abas.addTab(self._painel_ignore_completo, "Ignore Global")
        abas.addTab(painel_avancado, "Mais / Avançado")
        abas.setTabToolTip(0, "Cria e consulta versões locais nesta mesma aba.")
        abas.setTabToolTip(1, "Inspeciona mudanças antes de salvar.")
        abas.setTabToolTip(2, "Gerencia regras e caminhos presos no índice ou no histórico.")
        abas.setTabToolTip(3, "Agrupa ramificações, rascunhos guardados e histórico de arquivo.")
        abas.currentChanged.connect(self._ao_trocar_aba)
        self._abas_terminal = abas
        abas_alteracoes.currentChanged.connect(self._ao_trocar_aba_alteracoes)
        abas_avancado.currentChanged.connect(self._ao_trocar_aba_avancado)
        lay_git.addWidget(abas, 1)

        splitter.addWidget(lado_git)

        # ══════════════════════════════════════════════════════════════
        # LADO DIREITO — GITHUB
        # ══════════════════════════════════════════════════════════════
        lado_gh = QWidget()
        lado_gh.setStyleSheet("background:#0d0d0d;")
        lay_gh = QVBoxLayout(lado_gh)
        lay_gh.setContentsMargins(0, 0, 0, 0)
        lay_gh.setSpacing(0)

        lay_gh.addWidget(_cab_secao("GITHUB (Nuvem)"))
        lay_gh.addWidget(_sep_v())

        abas_gh = QTabWidget()
        abas_gh.setStyleSheet("""
            QTabWidget::pane  { border:none; background:#0d0d0d; }
            QTabBar::tab {
                background:#0a0a0a; color:#555;
                padding:4px 10px; font-size:10px;
                border:none; border-right:1px solid #1a1a1a;
            }
            QTabBar::tab:selected { color:#c9d1d9; background:#0d0d0d; }
            QTabBar::tab:hover    { color:#c9d1d9; }
        """)

        # Aba 0 — Conta
        painel_conta = QWidget()
        painel_conta.setStyleSheet("background:#0d0d0d;")
        lay_conta = QVBoxLayout(painel_conta)
        lay_conta.setContentsMargins(8, 8, 8, 8)
        lay_conta.setSpacing(6)
        lay_conta.addWidget(_descricao_painel(
            "Confira a conta conectada e as permissões disponíveis para as ações do GitHub."
        ))
        lay_conta.addWidget(self._gh_lbl_usuario)
        lay_conta.addWidget(self._gh_lbl_estado)
        lay_conta.addWidget(self._gh_lbl_escopos)
        lay_conta.addWidget(self._btn_gerenciar_token)
        lay_conta.addWidget(self._btn_sair_conta)
        lay_conta.addStretch()

        # Aba 1 — Repositório
        painel_repo = QWidget()
        painel_repo.setStyleSheet("background:#0d0d0d;")
        lay_repo = QVBoxLayout(painel_repo)
        lay_repo.setContentsMargins(8, 8, 8, 8)
        lay_repo.setSpacing(6)
        lay_repo.addWidget(_descricao_painel(
            "Use o seletor ao lado de GITHUB para criar ou conectar um repositório."
        ))
        lbl_repo_titulo = QLabel("Repositório remoto:")
        lbl_repo_titulo.setStyleSheet("font-size:10px; color:#555; background:transparent;")
        lay_repo.addWidget(lbl_repo_titulo)
        lay_repo.addWidget(self._gh_lbl_repo_url)
        lay_repo.addSpacing(6)
        lay_repo.addWidget(self._btn_reconectar)
        lay_repo.addWidget(self._btn_desvincular)
        lay_repo.addWidget(self._btn_deletar_repo)
        self._btn_reconectar.setVisible(True)
        lay_repo.addStretch()

        # Aba 2 — Enviar
        painel_enviar = QWidget()
        painel_enviar.setStyleSheet("background:#0d0d0d;")
        lay_enviar = QVBoxLayout(painel_enviar)
        lay_enviar.setContentsMargins(8, 8, 8, 8)
        lay_enviar.setSpacing(6)
        lay_enviar.addWidget(_descricao_painel(
            "Envia versões locais prontas. Arquivos ignorados ou acima de 100 MB precisam ser removidos do histórico local."
        ))
        lay_enviar.addSpacing(4)
        lay_enviar.addWidget(self._btn_enviar)
        self._painel_commits_pendentes = PainelCommitsPendentes(
            self._ao_enviar_ate,
            self._ao_desfazer_ultimo_commit,
            self._ao_limpar_historico_bloqueado,
        )
        lay_enviar.addWidget(self._painel_commits_pendentes, 1)

        # Aba 3 — Baixar
        painel_baixar = QWidget()
        painel_baixar.setStyleSheet("background:#0d0d0d;")
        lay_baixar = QVBoxLayout(painel_baixar)
        lay_baixar.setContentsMargins(8, 8, 8, 8)
        lay_baixar.setSpacing(6)
        lay_baixar.addWidget(_descricao_painel(
            "Atualiza o projeto com alterações do GitHub. Salve antes as mudanças locais."
        ))
        lay_baixar.addSpacing(4)
        lay_baixar.addWidget(self._btn_atualizar)
        lay_baixar.addStretch()

        abas_gh.addTab(painel_conta,   "Conta")
        abas_gh.addTab(painel_repo,    "Repositório")
        abas_gh.addTab(painel_enviar,  "Enviar")
        abas_gh.addTab(painel_baixar,  "Baixar")
        abas_gh.setTabToolTip(0, "Conta conectada e permissões da sessão.")
        abas_gh.setTabToolTip(1, "Vincula, cria ou apaga o repositório remoto.")
        abas_gh.setTabToolTip(2, "Consulta versões pendentes e envia ao GitHub.")
        abas_gh.setTabToolTip(3, "Atualiza o projeto com mudanças remotas.")
        abas_gh.currentChanged.connect(self._ao_trocar_aba_github)
        self._aba_github = abas_gh
        lay_gh.addWidget(abas_gh, 1)

        splitter.addWidget(lado_gh)

        # Proporção inicial: 68% Git | 32% GitHub
        splitter.setSizes([680, 320])

        lay_raiz.addWidget(splitter)
        self._painel_terminal = raiz
        self._painel_terminal_destruido = False
        raiz.destroyed.connect(self._ao_painel_terminal_destruido)
        self.atualizar_tema(tema_global())
        return raiz

    def _ao_painel_terminal_destruido(self, *_args):
        self._painel_terminal = None
        self._painel_terminal_destruido = True

    def _painel_terminal_disponivel(self) -> bool:
        """Indica se o painel que possui os controles ainda existe no Qt."""
        if not _qobject_valido(self):
            return False
        painel = getattr(self, "_painel_terminal", None)
        return _qobject_valido(painel)

    def _bloquear_botoes(self, bloquear: bool):
        try:
            if not _cpp_is_valid(self):
                return
        except RuntimeError:
            return
        for nome in (
            "_btn_salvar",
            "_btn_enviar",
            "_btn_atualizar",
            "_btn_historico",
            "_btn_reconectar",
            "_btn_desvincular",
            "_btn_deletar_repo",
        ):
            try:
                btn = getattr(self, nome, None)
                if btn is not None and _cpp_is_valid(btn):
                    btn.setEnabled(not bloquear)
            except RuntimeError:
                continue

        if bloquear or not self._caminho:
            return
        try:
            remoto_disponivel = self._verificar_remoto()
        except Exception:
            remoto_disponivel = False
        if not remoto_disponivel:
            for nome in ("_btn_enviar", "_btn_atualizar"):
                try:
                    btn = getattr(self, nome, None)
                    if btn is not None and _cpp_is_valid(btn):
                        btn.setEnabled(False)
                except RuntimeError:
                    continue

    def _atualizar_info(self):
        if not self._caminho:
            return
        if not self._git.eh_repositorio_git(self._caminho):
            self._btn_ver_alteracoes.setText("  Git não inicializado")
            self._lbl_info.setText("")
            return
        branch   = self._git.branch_atual(self._caminho)
        r_log = self._git._executar(
            ["log", "-1", "--format=%h %s"],
            self._caminho,
        )
        if r_log.ok and r_log.saida.strip():
            hash_msg = r_log.saida.strip()
        else:
            hash_msg = "Repositório inicializado · sem commits"
        self._btn_ver_alteracoes.setText(f"  {branch}")
        self._lbl_info.setText(f"{branch}   {hash_msg}")

    # ── Ações dos botões principais ───────────────────────────────────

    def _ao_ver_arquivos_ignorados(self, caminho: str):
        if self._caminho != caminho:
            self._terminal.limpar_acao_recuperacao()
            self._terminal.aviso("O projeto aberto mudou.")
            return

        self._terminal.limpar_acao_recuperacao()
        self._terminal.info("Verificando arquivos ignorados pelo Git...")
        self._bloquear_botoes(True)

        def _listar():
            return self._git.arquivos_ignorados(caminho)

        def _concluido(resultado):
            self._bloquear_botoes(False)
            if self._caminho != caminho:
                self._terminal.aviso(
                    "O projeto aberto mudou. A lista não foi exibida."
                )
                return
            if not resultado or not resultado.ok:
                erro = getattr(resultado, "erro", "") or (
                    "Não consegui consultar os arquivos ignorados."
                )
                self._terminal.erro(erro)
                self._terminal.mostrar_acao_recuperacao(
                    "Copiar detalhes do erro",
                    lambda: self._copiar_diagnostico_git(erro),
                )
                return

            caminhos = [
                linha for linha in resultado.saida.splitlines() if linha
            ]
            if not caminhos:
                self._terminal.info(
                    "Não encontrei arquivos ignorados fora do controle do Git."
                )
                return

            self._terminal.info(
                f"Encontrei {len(caminhos)} arquivo(s) ignorado(s)."
            )
            _DialogArquivosIgnorados(caminhos, self).exec()

        ponte = _em_thread(_listar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_salvar(self):
        if not self._caminho:

            return
        if self._evento_cancelamento_git is not None:
            self._terminal.aviso(
                "Aguarde o encerramento da operação Git atual antes de salvar."
            )
            return

        self._terminal.limpar_acao_recuperacao()
        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info("Verificando Ignore Global e alterações...")
        self._bloquear_botoes(True)

        def _preparar():
            limpeza = self._git.limpar_cache_ignore_global(
                caminho,
                cancel_event=evento,
            )
            if not limpeza.ok:
                return limpeza, [], None
            alterados, estado = self._git.arquivos_alterados_resultado(
                caminho
            )
            return limpeza, alterados, estado

        def _apos_preparar(resultado):
            self._finalizar_cancelamento_git(evento)
            if evento.is_set():
                self._terminal.aviso("Preparação do salvamento cancelada.")
                return
            try:
                limpeza, alterados, resultado_status = resultado
            except (TypeError, ValueError):
                self._terminal.erro(
                    "Não consegui preparar os arquivos para salvar."
                )
                return
            if not limpeza or not limpeza.ok:
                erro_limpeza = getattr(limpeza, "erro", "") or (
                    "Não consegui limpar arquivos do Ignore Global."
                )
                self._terminal.erro(erro_limpeza)
                log.erro(
                    _ARQ, "_ao_salvar", "limpeza Ignore Global falhou",
                    erro_limpeza,
                )
                return
            if not resultado_status or not resultado_status.ok:
                erro_status = getattr(resultado_status, "erro", "") or (
                    "Não consegui verificar as alterações do projeto."
                )
                log.erro(_ARQ, "_ao_salvar", "git status falhou", erro_status)
                self._mostrar_erro_pre_salvamento(caminho, erro_status)
                return

            if not alterados:
                self._terminal.info("Nenhuma alteração detectada para salvar.")
                self._terminal.info(
                    "Se esperava salvar arquivos, eles podem estar ignorados "
                    "pelo .gitignore."
                )
                self._carregar_tamanho_alteracoes()
                self._terminal.mostrar_acao_recuperacao(
                    "Ver arquivos ignorados",
                    lambda: self._ao_ver_arquivos_ignorados(caminho),
                )
                return

            self._preparar_salvamento_com_alteracoes(caminho, alterados)

        ponte = _em_thread(_preparar, _apos_preparar, self)
        self._pontes.append(ponte)

    def _preparar_salvamento_com_alteracoes(
        self,
        caminho: str,
        alterados: list[dict],
    ):
        if self._caminho != caminho:
            self._terminal.aviso("O projeto aberto mudou.")
            return

        mensagem = self._entrada_mensagem_commit.text().strip()
        if not mensagem:
            mensagem = "Versão salva pelo hen Editor"

        self._terminal.info("Consultando tags e preparando VERSION...")

        def _preparar_versao():
            return preparar_versao_commit(caminho)

        def _versao_pronta(resultado):
            if self._caminho != caminho:
                self._terminal.aviso("O projeto aberto mudou.")
                return
            try:
                versao_atual, nova_versao = resultado
            except (TypeError, ValueError):
                erro = "Não consegui preparar a versão para o commit."
                self._terminal.erro(erro)
                log.erro(_ARQ, "_ao_salvar", erro)
                return

            mensagem_commit = f"{nova_versao} — {mensagem}"
            self._atualizar_rotulo_botao_salvar()
            self._iniciar_salvamento_git(
                mensagem=mensagem_commit,
                nova_versao=nova_versao,
                versao_atual=versao_atual,
                qtd_arquivos=len(alterados),
            )

        ponte = _em_thread(_preparar_versao, _versao_pronta, self)
        self._pontes.append(ponte)

    def _mostrar_erro_pre_salvamento(self, caminho: str, erro: str):
        if self._caminho != caminho:
            self._terminal.aviso("O projeto aberto mudou.")
            return

        categoria = self._git.classificar_erro_salvamento(erro)
        mensagens = {
            "index_lock": (
                "O Git encontrou a trava index.lock ao verificar o projeto."
            ),
            "diretorio_nao_confiavel": (
                "O Git bloqueou esta pasta porque o proprietário não "
                "corresponde ao usuário atual."
            ),
            "outra_trava": (
                "Outra trava do Git está ativa. Feche operações concorrentes "
                "antes de verificar novamente."
            ),
            "permissao": (
                "O Git não tem permissão para ler esta pasta. Confira as "
                "permissões ou se outro programa está usando o projeto."
            ),
            "repositorio_invalido": (
                "Esta pasta não parece ser um repositório Git válido."
            ),
            "indice_corrompido": (
                "O índice do Git parece danificado; não vou substituí-lo "
                "automaticamente."
            ),
            "objetos_corrompidos": (
                "O banco de objetos do Git pode estar danificado. Não vou "
                "alterar nem recriar arquivos automaticamente."
            ),
            "configuracao_invalida": (
                "O Git encontrou uma configuração inválida. Confira o "
                "diagnóstico antes de editá-la."
            ),
        }
        self._terminal.erro(
            mensagens.get(
                categoria,
                "Não consegui verificar as alterações deste projeto.",
            )
        )
        self._terminal.info(f"Detalhe técnico: {erro}")

        if categoria == "index_lock":
            self._mostrar_acao_recuperacao_index_lock(
                caminho, "", "", "", 0,
                apos_recuperacao=self._ao_salvar,
            )
        elif categoria == "diretorio_nao_confiavel":
            self._terminal.mostrar_acao_recuperacao(
                "Confiar nesta pasta e tentar de novo",
                lambda: self._ao_confiar_diretorio_git(
                    caminho, "", "", "", 0,
                    apos_configurar=self._ao_salvar,
                ),
            )
        elif categoria in {"outra_trava", "permissao"}:
            self._terminal.mostrar_acao_recuperacao(
                "Verificar novamente",
                self._ao_salvar,
            )
        elif categoria in {"sem_espaco", "timeout"}:
            self._terminal.mostrar_acao_recuperacao(
                "Verificar novamente",
                self._ao_salvar,
            )
        else:
            self._terminal.mostrar_acao_recuperacao(
                "Copiar detalhes do erro",
                lambda: self._copiar_diagnostico_git(erro),
            )

    def _iniciar_salvamento_git(
        self,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
        tentativa_recuperacao: bool = False,
        index_lock_ja_recuperado: bool = False,
    ):
        caminho = self._caminho
        if not caminho:
            return

        self._terminal.limpar_acao_recuperacao()
        texto = (
            "Tentando salvar a versão novamente..."
            if tentativa_recuperacao
            else "Salvando versão..."
        )
        self._terminal.info(texto)
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._bloquear_botoes(True)
        log.info(_ARQ, "_ao_salvar", f"commit em {caminho}")

        def _salvar():
            resultado = self._git.salvar_versao(
                caminho,
                mensagem,
                cancel_event=evento,
            )
            if (
                resultado
                and resultado.ok
                and nova_versao
                and nova_versao != versao_atual
            ):
                try:
                    from COMPARTILHADO_.versionamento import (
                        registrar_changelog_commit,
                    )

                    registrar_changelog_commit(
                        caminho,
                        mensagem.split("—", 1)[-1].strip()
                        if "—" in mensagem
                        else mensagem,
                        nova_versao,
                    )
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_iniciar_salvamento_git._salvar",
                        "falha ao registrar o CHANGELOG após commit",
                    )
            return resultado

        def _analisar_arquivos():
            return self._git.arquivos_pesados(
                caminho,
                cancel_event=evento,
            )

        def _apos_analise(resultado_analise):
            if evento.is_set():
                self._finalizar_cancelamento_git(evento)
                return
            try:
                pesados, estado = resultado_analise
            except (TypeError, ValueError):
                pesados, estado = [], None
            if not estado or not estado.ok:
                self._finalizar_cancelamento_git(evento)
                erro = getattr(estado, "erro", "") or (
                    "Não consegui verificar o tamanho dos arquivos."
                )
                self._terminal.erro(erro)
                return
            if pesados:
                nomes = ", ".join(
                    f"{item['caminho']} ({item['tamanho_bytes'] / (1024 * 1024):.1f} MB)"
                    for item in pesados[:5]
                )
                self._terminal.aviso(
                    "Arquivo(s) acima de 100 MB antes do salvamento: "
                    f"{nomes}"
                )
            ponte_salvar = _em_thread(_salvar, _concluido, self)
            self._pontes.append(ponte_salvar)

        def _concluido(r):
            if not _cpp_is_valid(self):
                return

            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            painel_disponivel = self._painel_terminal_disponivel()
            if r and r.ok:
                if painel_disponivel:
                    self._terminal.ok(
                        f"{qtd_arquivos} arquivo{'s' if qtd_arquivos != 1 else ''} "
                        f"salvo{'s' if qtd_arquivos != 1 else ''}"
                    )
                    if nova_versao and nova_versao != versao_atual:
                        self._terminal.versao_incrementada(nova_versao)
                    self._atualizar_info()
                    self._atualizar_aba_atual()
                    self._atualizar_rotulo_botao_salvar()
                    self._tamanho_alteracoes_bytes = 0
                    self._carregar_tamanho_alteracoes()
                    self._ao_historico()
                self.commit_realizado.emit()
            else:
                erro = getattr(r, "erro", "") or "Não foi possível concluir o salvamento."
                log.erro(_ARQ, "_ao_salvar", "commit falhou", erro)
                if not painel_disponivel:
                    return
                if evento.is_set() or "operação cancelada" in erro.casefold():
                    self._terminal.aviso(
                        "Salvamento cancelado. Confira as alterações no Git antes de tentar novamente."
                    )
                    return
                categoria = self._git.classificar_erro_salvamento(erro)
                if categoria == "index_lock":
                    if index_lock_ja_recuperado:
                        self._terminal.erro(
                            "O Git continua bloqueado por index.lock. "
                            "A tentativa automática terminou; aguarde o Git "
                            "e tente salvar novamente."
                        )
                    else:
                        self._terminal.erro(
                            "O Git ficou bloqueado por um arquivo temporário "
                            "(index.lock). Se nenhuma operação do Git estiver "
                            "em andamento, use o botão abaixo para tentar corrigir."
                        )
                        if self._caminho == caminho:
                            self._mostrar_acao_recuperacao_index_lock(
                                caminho, mensagem, nova_versao,
                                versao_atual, qtd_arquivos,
                            )
                elif categoria == "diretorio_nao_confiavel":
                    self._terminal.erro(
                        "O Git bloqueou esta pasta porque o proprietário "
                        "não corresponde ao usuário atual."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Confiar nesta pasta e tentar de novo",
                            lambda: self._ao_confiar_diretorio_git(
                                caminho, mensagem, nova_versao,
                                versao_atual, qtd_arquivos,
                            ),
                        )
                elif categoria == "outra_trava":
                    self._terminal.erro(
                        "Outra trava do Git está ativa. Feche operações do Git "
                        "neste projeto e tente novamente; nenhuma trava será "
                        "apagada automaticamente."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._mostrar_acao_tentar_salvamento(
                            caminho, mensagem, nova_versao,
                            versao_atual, qtd_arquivos,
                        )
                elif categoria == "identidade":
                    self._terminal.erro(
                        "O Git precisa de um nome e e-mail para registrar "
                        "esta versão."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Configurar nome e e-mail",
                            lambda: self._ao_configurar_identidade_salvamento(
                                caminho, mensagem, nova_versao,
                                versao_atual, qtd_arquivos,
                            ),
                        )
                elif categoria == "conflito":
                    self._terminal.erro(
                        "Há arquivos em conflito. Resolva-os antes de salvar "
                        "uma nova versão."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Abrir alterações",
                            self._abrir_painel_git,
                        )
                elif categoria == "hook":
                    self._terminal.erro(
                        "Uma verificação do projeto bloqueou o commit. "
                        "Corrija o motivo indicado abaixo; não vou ignorar "
                        "a verificação automaticamente."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Abrir alterações",
                            self._abrir_painel_git,
                        )
                elif categoria == "filtro_arquivo":
                    self._terminal.erro(
                        "Um filtro de arquivo, como Git LFS, falhou. Confira "
                        "a instalação e a configuração do filtro e tente de novo."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._mostrar_acao_tentar_salvamento(
                            caminho, mensagem, nova_versao,
                            versao_atual, qtd_arquivos,
                        )
                elif categoria == "timeout":
                    self._terminal.erro(
                        "O Git demorou além do limite. Confira as alterações "
                        "antes de tentar salvar novamente."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Conferir alterações",
                            self._abrir_painel_git,
                        )
                elif categoria == "pathspec":
                    self._terminal.erro(
                        "O Git não encontrou um dos caminhos para salvar. "
                        "Confira se os arquivos foram movidos ou removidos."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Abrir alterações",
                            self._abrir_painel_git,
                        )
                elif categoria == "submodulo_sem_commit":
                    self._terminal.erro(
                        "Um submódulo não tem uma versão selecionada. "
                        "Abra esse subprojeto, salve uma versão nele e tente "
                        "novamente."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Abrir alterações",
                            self._abrir_painel_git,
                        )
                elif categoria == "sem_alteracoes":
                    self._terminal.info(
                        "O Git não encontrou alterações novas para registrar."
                    )
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Ver alterações",
                            self._abrir_painel_git,
                        )
                elif categoria == "sem_espaco":
                    self._terminal.erro(
                        "O disco está sem espaço. Libere espaço e use o botão "
                        "para tentar salvar novamente."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._mostrar_acao_tentar_salvamento(
                            caminho, mensagem, nova_versao,
                            versao_atual, qtd_arquivos,
                        )
                elif categoria == "permissao":
                    self._terminal.erro(
                        "O Git não conseguiu gravar nesta pasta. Feche outros "
                        "programas que usam o projeto ou confira as permissões; "
                        "depois tente novamente."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._mostrar_acao_tentar_salvamento(
                            caminho, mensagem, nova_versao,
                            versao_atual, qtd_arquivos,
                        )
                elif categoria == "caminho_longo" and os.name == "nt":
                    self._terminal.erro(
                        "O caminho de um arquivo é longo demais para o Git "
                        "neste Windows."
                    )
                    self._terminal.info(f"Detalhe: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Ativar caminhos longos e tentar de novo",
                            lambda: self._ao_ativar_caminhos_longos(
                                caminho, mensagem, nova_versao,
                                versao_atual, qtd_arquivos,
                            ),
                        )
                else:
                    mensagens = {
                        "caminho_longo": (
                            "O caminho de um arquivo é longo demais para o Git. "
                            "Confira o caminho e a configuração do sistema."
                        ),
                        "indice_corrompido": (
                            "O índice do Git parece estar danificado. Não vou "
                            "substituí-lo automaticamente para proteger suas "
                            "alterações."
                        ),
                        "objetos_corrompidos": (
                            "Os dados internos do Git parecem danificados. "
                            "Não vou recriá-los automaticamente para proteger "
                            "o histórico."
                        ),
                        "configuracao_invalida": (
                            "A configuração do Git parece inválida. Confira "
                            "o detalhe antes de editar qualquer arquivo."
                        ),
                        "repositorio_invalido": (
                            "Esta pasta não parece ser um repositório Git "
                            "válido. Confira o projeto conectado antes de "
                            "tentar reparar."
                        ),
                    }
                    mensagem_amigavel = mensagens.get(
                        categoria,
                        "O salvamento falhou e não reconheci uma correção "
                        "segura para este erro.",
                    )
                    self._terminal.erro(mensagem_amigavel)
                    self._terminal.info(f"Detalhe técnico: {erro}")
                    if self._caminho == caminho:
                        self._terminal.mostrar_acao_recuperacao(
                            "Copiar detalhes do erro",
                            lambda: self._copiar_diagnostico_git(erro),
                        )

        p = _em_thread(_analisar_arquivos, _apos_analise, self)
        self._pontes.append(p)

    def _mostrar_acao_tentar_salvamento(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
    ):
        self._terminal.mostrar_acao_recuperacao(
            "Tentar salvar novamente",
            lambda: self._ao_tentar_salvamento_novamente(
                caminho, mensagem, nova_versao, versao_atual, qtd_arquivos
            ),
        )

    def _ao_tentar_salvamento_novamente(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
    ):
        if self._caminho != caminho:
            self._terminal.limpar_acao_recuperacao()
            self._terminal.aviso(
                "O projeto aberto mudou. Salve novamente no projeto atual."
            )
            return
        self._iniciar_salvamento_git(
            mensagem, nova_versao, versao_atual, qtd_arquivos,
            tentativa_recuperacao=True,
        )

    def _copiar_diagnostico_git(self, erro: str):
        QApplication.clipboard().setText(erro or "")
        self._terminal.info("Detalhes do erro copiados.")

    def _ao_confiar_diretorio_git(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
        apos_configurar=None,
    ):
        if self._caminho != caminho:
            self._terminal.limpar_acao_recuperacao()
            self._terminal.aviso("O projeto aberto mudou.")
            return

        self._terminal.limpar_acao_recuperacao()
        if not HenPopup.confirmar(
            "Confiar neste repositório",
            "Adicionar somente este caminho à lista global de repositórios "
            "confiáveis do Git e tentar salvar novamente?",
            informativo=(
                "Faça isso apenas se você controla esta pasta. A configuração "
                "vale para os repositórios Git do seu usuário; nenhum arquivo "
                "do projeto será apagado ou sobrescrito."
            ),
            parent=self,
        ):
            self._terminal.info("Configuração cancelada.")
            return

        self._bloquear_botoes(True)
        self._terminal.info("Adicionando este repositório à lista confiável...")

        def _configurar():
            return self._git.adicionar_diretorio_seguro_global(caminho)

        def _concluido(resultado):
            if self._caminho != caminho:
                self._bloquear_botoes(False)
                self._terminal.aviso(
                    "O projeto aberto mudou. O salvamento não foi repetido."
                )
                return
            if not resultado or not resultado.ok:
                self._bloquear_botoes(False)
                erro_config = getattr(resultado, "erro", "") or (
                    "Não consegui adicionar esta pasta à lista confiável."
                )
                self._terminal.erro(erro_config)
                self._terminal.mostrar_acao_recuperacao(
                    "Copiar detalhes do erro",
                    lambda: self._copiar_diagnostico_git(erro_config),
                )
                return
            self._terminal.ok("Repositório autorizado pelo Git.")
            if callable(apos_configurar):
                self._bloquear_botoes(False)
                apos_configurar()
            else:
                self._iniciar_salvamento_git(
                    mensagem, nova_versao, versao_atual, qtd_arquivos,
                    tentativa_recuperacao=True,
                )

        ponte = _em_thread(_configurar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_configurar_identidade_salvamento(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
    ):
        if self._caminho != caminho:
            self._terminal.limpar_acao_recuperacao()
            self._terminal.aviso(
                "O projeto aberto mudou. Salve novamente no projeto atual."
            )
            return

        self._terminal.limpar_acao_recuperacao()
        nome = self._git.obter_configuracao(caminho, "user.name")
        nome, ok = QInputDialog.getText(
            self, "Identidade do Git", "Nome usado nos commits:", text=nome
        )
        if not ok:
            self._terminal.info("Configuração cancelada.")
            return

        email = self._git.obter_configuracao(caminho, "user.email")
        email, ok = QInputDialog.getText(
            self, "Identidade do Git", "E-mail usado nos commits:", text=email
        )
        if not ok:
            self._terminal.info("Configuração cancelada.")
            return

        if not nome.strip() or not email.strip():
            self._terminal.erro("Informe um nome e um e-mail.")
            return

        if not HenPopup.confirmar(
            "Configurar identidade do Git",
            "Salvar nome e e-mail somente neste projeto e tentar salvar "
            "a versão novamente?",
            informativo=(
                "Esses dados serão usados como autor dos próximos commits "
                "deste repositório."
            ),
            parent=self,
        ):
            self._terminal.info("Configuração cancelada.")
            return

        self._bloquear_botoes(True)
        self._terminal.info("Configurando identidade neste projeto...")

        def _configurar():
            return self._git.configurar_identidade_local(
                caminho, nome, email
            )

        def _concluido(resultado):
            if self._caminho != caminho:
                self._bloquear_botoes(False)
                self._terminal.aviso(
                    "O projeto aberto mudou. O salvamento não foi repetido."
                )
                return
            if not resultado or not resultado.ok:
                self._bloquear_botoes(False)
                erro_config = getattr(resultado, "erro", "") or (
                    "Não consegui configurar a identidade do Git."
                )
                self._terminal.erro(erro_config)
                self._terminal.mostrar_acao_recuperacao(
                    "Copiar detalhes do erro",
                    lambda: self._copiar_diagnostico_git(erro_config),
                )
                return
            self._terminal.ok("Identidade configurada neste projeto.")
            self._iniciar_salvamento_git(
                mensagem, nova_versao, versao_atual, qtd_arquivos,
                tentativa_recuperacao=True,
            )

        ponte = _em_thread(_configurar, _concluido, self)
        self._pontes.append(ponte)

    def _ao_ativar_caminhos_longos(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
    ):
        if self._caminho != caminho:
            self._terminal.limpar_acao_recuperacao()
            self._terminal.aviso(
                "O projeto aberto mudou. Salve novamente no projeto atual."
            )
            return

        self._terminal.limpar_acao_recuperacao()
        if not HenPopup.confirmar(
            "Ativar caminhos longos",
            "Ativar suporte a caminhos longos somente neste repositório e "
            "tentar salvar novamente?",
            parent=self,
        ):
            self._terminal.info("Configuração cancelada.")
            return

        self._bloquear_botoes(True)
        self._terminal.info("Ativando caminhos longos neste projeto...")

        def _configurar():
            return self._git.ativar_caminhos_longos_local(caminho)

        def _concluido(resultado):
            if self._caminho != caminho:
                self._bloquear_botoes(False)
                self._terminal.aviso(
                    "O projeto aberto mudou. O salvamento não foi repetido."
                )
                return
            if not resultado or not resultado.ok:
                self._bloquear_botoes(False)
                erro_config = getattr(resultado, "erro", "") or (
                    "Não consegui ativar caminhos longos."
                )
                self._terminal.erro(erro_config)
                self._terminal.mostrar_acao_recuperacao(
                    "Copiar detalhes do erro",
                    lambda: self._copiar_diagnostico_git(erro_config),
                )
                return
            self._terminal.ok("Suporte a caminhos longos ativado.")
            self._iniciar_salvamento_git(
                mensagem, nova_versao, versao_atual, qtd_arquivos,
                tentativa_recuperacao=True,
            )

        ponte = _em_thread(_configurar, _concluido, self)
        self._pontes.append(ponte)

    def _mostrar_acao_recuperacao_index_lock(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
        apos_recuperacao=None,
    ):
        self._terminal.mostrar_acao_recuperacao(
            "Destravar e tentar de novo",
            lambda: self._ao_recuperar_index_lock(
                caminho, mensagem, nova_versao, versao_atual, qtd_arquivos,
                apos_recuperacao,
            ),
        )

    def _ao_recuperar_index_lock(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
        apos_recuperacao=None,
    ):
        if self._caminho != caminho:
            self._terminal.limpar_acao_recuperacao()
            self._terminal.aviso(
                "O projeto aberto mudou. Salve novamente no projeto atual."
            )
            return

        self._bloquear_botoes(True)
        self._terminal.info("Verificando se é seguro corrigir a trava...")

        def _verificar():
            return self._git.verificar_index_lock(caminho)

        def _verificado(r):
            if self._caminho != caminho:
                self._bloquear_botoes(False)
                self._terminal.aviso(
                    "O projeto aberto mudou. Nenhum arquivo foi removido."
                )
                return

            if not r or not r.ok:
                self._bloquear_botoes(False)
                erro = getattr(r, "erro", "") or (
                    "Não consegui verificar a trava. Nenhum arquivo foi removido."
                )
                log.aviso(_ARQ, "_ao_recuperar_index_lock", erro)
                self._terminal.aviso(erro)
                self._mostrar_acao_recuperacao_index_lock(
                    caminho, mensagem, nova_versao, versao_atual, qtd_arquivos,
                    apos_recuperacao,
                )
                return

            if r.saida == "ausente":
                self._terminal.info(
                    "A trava já não está presente. Vou verificar o Git novamente."
                )
                self._continuar_apos_recuperar_index_lock(
                    caminho, mensagem, nova_versao, versao_atual,
                    qtd_arquivos, apos_recuperacao,
                )
                return

            if not HenPopup.confirmar(
                "Destravar o Git",
                "Remover somente o arquivo temporário index.lock e continuar? "
                "Nenhum arquivo do projeto será apagado.",
                informativo=(
                    "Se outra operação do Git estiver em andamento, aguarde e "
                    "tente novamente."
                ),
                parent=self,
            ):
                self._bloquear_botoes(False)
                self._terminal.info("Recuperação cancelada. Nenhum arquivo foi removido.")
                self._mostrar_acao_recuperacao_index_lock(
                    caminho, mensagem, nova_versao, versao_atual, qtd_arquivos,
                    apos_recuperacao,
                )
                return

            self._terminal.info("Removendo apenas a trava do Git...")

            def _remover():
                return self._git.remover_index_lock(caminho)

            def _removido(resultado):
                if self._caminho != caminho:
                    self._bloquear_botoes(False)
                    self._terminal.aviso(
                        "O projeto aberto mudou. O salvamento não foi repetido."
                    )
                    return

                if not resultado or not resultado.ok:
                    self._bloquear_botoes(False)
                    erro_remocao = getattr(resultado, "erro", "") or (
                        "Não consegui remover a trava. Nenhum arquivo do projeto "
                        "foi apagado."
                    )
                    log.aviso(
                        _ARQ, "_ao_recuperar_index_lock", erro_remocao
                    )
                    self._terminal.aviso(erro_remocao)
                    self._mostrar_acao_recuperacao_index_lock(
                        caminho, mensagem, nova_versao,
                        versao_atual, qtd_arquivos, apos_recuperacao,
                    )
                    return

                self._terminal.ok("Trava removida com segurança.")
                self._continuar_apos_recuperar_index_lock(
                    caminho, mensagem, nova_versao, versao_atual,
                    qtd_arquivos, apos_recuperacao,
                    index_lock_ja_recuperado=True,
                )

            ponte_remocao = _em_thread(_remover, _removido, self)
            self._pontes.append(ponte_remocao)

        ponte_verificacao = _em_thread(_verificar, _verificado, self)
        self._pontes.append(ponte_verificacao)

    def _continuar_apos_recuperar_index_lock(
        self,
        caminho: str,
        mensagem: str,
        nova_versao: str,
        versao_atual: str,
        qtd_arquivos: int,
        apos_recuperacao=None,
        index_lock_ja_recuperado: bool = False,
    ):
        if callable(apos_recuperacao):
            self._bloquear_botoes(False)
            apos_recuperacao()
            return
        self._iniciar_salvamento_git(
            mensagem, nova_versao, versao_atual, qtd_arquivos,
            tentativa_recuperacao=True,
            index_lock_ja_recuperado=index_lock_ja_recuperado,
        )

    def _ao_enviar(self):
        if not self._caminho:

            return
        if self._evento_cancelamento_git is not None:
            self._terminal.aviso(
                "Aguarde o encerramento da operação Git atual antes de enviar."
            )
            return

        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa")

            return
        cache = self._commits_pendentes_cache or {}
        if not cache.get("commits"):
            self._terminal.info(
                "Não há versões pendentes carregadas para enviar."
            )
            if self._painel_commits_pendentes is not None:
                self._carregar_commits_pendentes()
            return

        if not HenPopup.confirmar(
            "Enviar para o GitHub",
            "Enviar os commits locais para o repositório remoto?",
            informativo="Esta ação enviará todos os commits não publicados.",
            parent=self,
        ):
            return

        arquivos_pesados = cache.get("arquivos_pesados", [])
        if not arquivos_pesados:
            arquivos_pesados = [
                item
                for commit in cache.get("commits", [])
                for item in commit.get("arquivos_pesados", [])
            ]
        if arquivos_pesados:
            nomes = ", ".join(
                f"{item.get('caminho', '')} "
                f"({int(item.get('tamanho_bytes', 0) or 0):,} bytes)"
                for item in arquivos_pesados[:5]
            )
            self._terminal.aviso(
                f"Arquivo(s) individual(is) no limite GitHub: {nomes}"
            )
        arquivos_ignorados = cache.get("arquivos_ignorados", [])
        if arquivos_ignorados:
            nomes = ", ".join(arquivos_ignorados[:5])
            self._terminal.aviso(
                "Aviso: os commits pendentes contêm arquivos listados no "
                f".gitignore / Ignore Global: {nomes}"
            )

        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info("Enviando para o GitHub...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_ao_enviar", f"push de {caminho}")

        def _enviar():
            resultado = self._git.enviar_para_github(
                caminho,
                token,
                cancel_event=evento,
            )
            if resultado and resultado.ok:
                try:
                    from COMPARTILHADO_.versionamento import registrar_push

                    registrar_push(caminho)
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_ao_enviar._enviar",
                        "falha ao registrar o push no CHANGELOG",
                    )
            return resultado

        def _concluido(r):
            if not _cpp_is_valid(self):
                return

            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            painel_disponivel = self._painel_terminal_disponivel()
            if r and r.ok:
                if painel_disponivel:
                    self._terminal.ok(
                        r.saida
                        if getattr(r, "sincronizado", False)
                        else "Envio concluído"
                    )
                log.ok(_ARQ, "_ao_enviar", "push concluído")
                self.push_realizado.emit()
            else:
                erro = getattr(r, "erro", "") or "Erro não informado."
                if evento.is_set() or "operação cancelada" in erro.casefold():
                    if painel_disponivel:
                        self._terminal.aviso(
                            "Envio cancelado. Confira o estado do GitHub antes de tentar novamente."
                        )
                    return
                if getattr(r, "tipo", "") in {
                    "conflito_sincronizacao",
                    "falha_abortar_sincronizacao",
                }:
                    self._tratar_conflito_envio(r)
                    log.erro(
                        _ARQ, "_ao_enviar", "conflito ao sincronizar", erro
                    )
                    return
                if not painel_disponivel:
                    log.erro(
                        _ARQ, "_ao_enviar", "push falhou",
                        erro,
                    )
                    return
                erro_lower = erro.lower()
                if (
                    "ignore global" in erro_lower
                    or "arquivos bloqueados" in erro_lower
                    or "envio bloqueado" in erro_lower
                ):
                    self._terminal.erro(erro)
                    log.erro(_ARQ, "_ao_enviar", "push bloqueado por ignore global", erro)
                    self._commits_pendentes_cache = None
                    if self._aba_github is not None:
                        self._aba_github.setCurrentIndex(2)
                    self._carregar_commits_pendentes()
                    return
                if _push_bloqueado_por_segredo(erro):
                    locais = _locais_segredos_detectados(erro)
                    resumo_locais = (
                        "\n\nArquivos/linhas sinalizados:\n"
                        + "\n".join(f"• {local}" for local in locais)
                        if locais else ""
                    )
                    mensagem = (
                        "O GitHub bloqueou este envio pela proteção contra segredos "
                        "(GH013). O commit contém credenciais reconhecidas pelo GitHub.\n\n"
                        "O arquivo listado pode estar incluído no histórico mesmo que "
                        "tenha sido adicionado ao .gitignore depois."
                        f"{resumo_locais}\n\n"
                        "Forçar o envio ou baixar alterações não remove esses dados: "
                        "o GitHub continuará recusando o commit. O .gitignore também "
                        "não apaga arquivos que já entraram no histórico.\n\n"
                        "Revogue e gere novamente as credenciais expostas. Você pode "
                        "limpar todo o histórico Git local e tentar enviar novamente; "
                        "os arquivos do projeto serão mantidos e o .gitignore será aplicado."
                    )
                    self._terminal.erro(
                        "Envio bloqueado pela proteção de segredos do GitHub (GH013)."
                    )
                    self._terminal.info(
                        "Forçar ou baixar não resolve este bloqueio. "
                        "Veja o caminho e o commit indicados no erro do Git."
                    )
                    resp = HenPopup.escolher(
                        "GitHub bloqueou o envio",
                        mensagem,
                        opcoes=["Limpar histórico local e reenviar", "Agora não"],
                        parent=self,
                    )
                    if resp == 0:
                        self._ao_reiniciar_historico_e_reenviar()
                    log.erro(_ARQ, "_ao_enviar", "push bloqueado por segredo", erro)
                else:
                    self._terminal.erro(f"Falha ao enviar: {erro}")
                    log.erro(_ARQ, "_ao_enviar", "push falhou", erro)
                    HenPopup.escolher(
                        "Falha ao enviar para o GitHub",
                        f"O GitHub não aceitou o envio.\n\nDetalhe:\n{erro}",
                        opcoes=["Fechar"],
                        parent=self,
                    )

        p = _em_thread(_enviar, _concluido, self)
        self._pontes.append(p)

    def _ao_reiniciar_historico_e_reenviar(self):
        if not self._caminho:
            return

        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa")
            return

        if not HenPopup.confirmar(
            "Limpar histórico e reenviar",
            "Apagar todo o histórico Git local e publicar um commit novo?",
            informativo=(
                "Os arquivos do projeto serão mantidos; arquivos ignorados pelo "
                ".gitignore não serão adicionados ao novo commit. Todos os commits, "
                "branches, tags e stashes locais serão apagados. A branch atual no "
                "GitHub será substituída. Se o GitHub recusar o novo envio, o histórico "
                "local anterior será restaurado."
            ),
            parent=self,
        ):
            return

        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        caminho = self._caminho
        self._terminal.aviso(
            "Recriando o histórico local e tentando publicar um commit limpo..."
        )
        self._bloquear_botoes(True)
        log.info(
            _ARQ,
            "_ao_reiniciar_historico_e_reenviar",
            f"reinicializando Git em {self._caminho}",
        )

        def _reiniciar():
            resultado = self._git.reiniciar_historico_e_enviar(
                caminho,
                token,
                cancel_event=evento,
            )
            if resultado and resultado.ok:
                try:
                    from COMPARTILHADO_.versionamento import registrar_push

                    registrar_push(caminho)
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_ao_reiniciar_historico_e_reenviar._reiniciar",
                        "falha ao registrar o push no CHANGELOG",
                    )
            return resultado

        def _concluido(r):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            if r and r.ok:
                self._terminal.ok("Histórico limpo e envio concluído.")
                if r.saida.startswith("O envio foi concluído, mas"):
                    self._terminal.aviso(r.saida)
                else:
                    self._terminal.info(r.saida or (
                        "Os arquivos do projeto foram mantidos; o histórico agora começa "
                        "no novo commit."
                    ))
                self.push_realizado.emit()
                log.ok(
                    _ARQ,
                    "_ao_reiniciar_historico_e_reenviar",
                    "histórico reiniciado e enviado",
                )
                return

            erro = getattr(r, "erro", "") or "O Git não retornou detalhes do erro."
            if evento.is_set() or "operação cancelada" in erro.casefold():
                self._terminal.aviso(
                    "Reinicialização cancelada. Confira o estado do histórico local e do GitHub."
                )
                return
            if "continua guardado em:" in erro:
                situacao_historico = (
                    "A restauração automática não terminou. O caminho do histórico "
                    "anterior está nos detalhes abaixo; não apague essa pasta."
                )
            elif "histórico Git anterior foi restaurado localmente" in erro:
                situacao_historico = "O histórico Git anterior foi restaurado localmente."
            else:
                situacao_historico = (
                    "Confira os detalhes abaixo antes de repetir a operação."
                )
            self._terminal.erro(
                "Não foi possível limpar o histórico e publicar o novo commit."
            )
            if _push_bloqueado_por_segredo(erro):
                locais = _locais_segredos_detectados(erro)
                resumo_locais = (
                    "\n\nArquivos/linhas ainda sinalizados:\n"
                    + "\n".join(f"• {local}" for local in locais)
                    if locais else ""
                )
                mensagem = (
                    "O GitHub ainda encontrou credenciais nos arquivos que seriam "
                    "enviados. O envio não foi concluído.\n\n"
                    "Revogue e gere novamente as credenciais, confira os caminhos "
                    "sinalizados e verifique se as regras do .gitignore correspondem "
                    "ao caminho completo.\n\n"
                    f"{situacao_historico}"
                    f"{resumo_locais}"
                )
            else:
                mensagem = (
                    f"A IDE não concluiu a operação. {situacao_historico}\n\nDetalhe:\n"
                    + erro
                )
            HenPopup.escolher(
                "Não foi possível concluir",
                mensagem,
                opcoes=["Fechar"],
                parent=self,
            )
            log.erro(
                _ARQ,
                "_ao_reiniciar_historico_e_reenviar",
                "reinicialização/envio falhou",
                erro,
            )

        p = _em_thread(_reiniciar, _concluido, self)
        self._pontes.append(p)

    def _ao_forcar_envio(self):
        if not self._caminho:
            return

        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa")
            return

        if not HenPopup.confirmar(
            "Forçar envio",
            "Enviar descartando as alterações que estão no GitHub?",
            informativo="O que está no GitHub será substituído pelo que está aqui. Não tem volta.",
            parent=self,
        ):
            return

        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        caminho = self._caminho
        self._terminal.info("Forçando envio para o GitHub...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_ao_forcar_envio", f"force-push de {caminho}")

        def _forcar():
            resultado = self._git.enviar_forcado(
                caminho,
                token,
                cancel_event=evento,
            )
            if resultado and resultado.ok:
                try:
                    from COMPARTILHADO_.versionamento import registrar_push

                    registrar_push(caminho)
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_ao_forcar_envio._forcar",
                        "falha ao registrar o push no CHANGELOG",
                    )
            return resultado

        def _concluido(r):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            erro = getattr(r, "erro", "") or "O Git não retornou detalhes."
            if evento.is_set() or "operação cancelada" in erro.casefold():
                self._terminal.aviso("Envio forçado cancelado.")
                return
            if r and r.ok:
                self._terminal.ok("Envio forçado concluído")
                log.ok(_ARQ, "_ao_forcar_envio", "force-push concluído")
                self.push_realizado.emit()
            else:
                if _push_bloqueado_por_segredo(erro):
                    mensagem = (
                        "O envio forçado também foi bloqueado pela proteção contra "
                        "segredos do GitHub (GH013). Force-push só altera a relação "
                        "entre os históricos local e remoto; não ignora regras de "
                        "segurança.\n\n"
                        "Revogue e gere novamente as credenciais expostas. Depois, "
                        "remova-as dos arquivos e de todos os commits locais que "
                        "serão enviados. O .gitignore não limpa commits existentes."
                    )
                    self._terminal.erro(
                        "Envio forçado bloqueado por proteção de segredos (GH013)."
                    )
                else:
                    mensagem = (
                        "O envio forçado falhou.\n\n"
                        f"Detalhe:\n{erro}\n\n"
                        "O force-push não contorna regras de proteção do GitHub."
                    )
                    self._terminal.erro(f"Falha no envio forçado: {erro}")
                HenPopup.escolher(
                    "O GitHub recusou o envio",
                    mensagem,
                    opcoes=["Fechar"],
                    parent=self,
                )
                log.erro(_ARQ, "_ao_forcar_envio", "force-push falhou", erro)

        p = _em_thread(_forcar, _concluido, self)
        self._pontes.append(p)

    def _ao_baixar_e_reenviar(self):
        if not self._caminho:
            return

        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa")
            return

        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        caminho = self._caminho
        self._terminal.info("Baixando do GitHub e reenviando...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_ao_baixar_e_reenviar", f"pull+push de {caminho}")

        def _executar():
            resultado = self._git.baixar_e_reenviar(
                caminho,
                token,
                cancel_event=evento,
            )
            if resultado and resultado.ok:
                try:
                    from COMPARTILHADO_.versionamento import registrar_push

                    registrar_push(caminho)
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_ao_baixar_e_reenviar._executar",
                        "falha ao registrar o push no CHANGELOG",
                    )
            return resultado

        def _concluido(r):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            erro = getattr(r, "erro", "") or "O Git não retornou detalhes."
            if evento.is_set() or "operação cancelada" in erro.casefold():
                self._terminal.aviso("Baixar e reenviar foi cancelado.")
                return
            if r and r.ok:
                self._terminal.ok(
                    r.saida
                    if getattr(r, "sincronizado", False)
                    else "Baixado e reenviado com sucesso"
                )
                log.ok(_ARQ, "_ao_baixar_e_reenviar", "pull+push concluído")
                self.push_realizado.emit()
            elif getattr(r, "tipo", "") in {
                "conflito_sincronizacao",
                "falha_abortar_sincronizacao",
            }:
                self._tratar_conflito_envio(r)
            else:
                mensagem = (
                    f"Falha ao baixar e reenviar: {erro}\n"
                    "Se houver conflito, resolva os arquivos marcados e tente novamente."
                )
                self._terminal.erro(mensagem)
                _popup_falha_git(
                    self, "Não foi possível baixar e reenviar", mensagem
                )
                log.erro(_ARQ, "_ao_baixar_e_reenviar", "pull+push falhou", erro)

        p = _em_thread(_executar, _concluido, self)
        self._pontes.append(p)

    def _ao_atualizar(self):
        if not self._caminho:

            return

        token = config_github().token
        if not token:
            self._terminal.erro("Erro: não há sessão ativa para baixar do GitHub")
            return

        if not HenPopup.confirmar(
            "Baixar do GitHub",
            "Baixar alterações do repositório remoto?",
            informativo="Salve no Git antes para não perder alterações locais.",
            parent=self,
        ):
            return

        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info("Verificando atualizações...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_ao_atualizar", f"pull em {self._caminho}")

        def _atualizar():
            return self._git.atualizar_projeto(
                self._caminho,
                token,
                cancel_event=evento,
            )

        def _concluido(r):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            erro = getattr(r, "erro", "") or "O Git não retornou detalhes."
            if evento.is_set() or "operação cancelada" in erro.casefold():
                self._terminal.aviso("Atualização do GitHub cancelada.")
                return
            if r and r.ok:
                if "Already up to date" in r.saida or "up to date" in r.saida.lower():
                    self._terminal.info("Projeto já está atualizado")
                else:
                    self._terminal.ok("Projeto atualizado")
                self._atualizar_info()
                self._atualizar_aba_atual()
                log.ok(_ARQ, "_ao_atualizar", "pull concluído")
                self.atualizacao_realizada.emit()
            else:
                mensagem = f"Falha ao baixar do GitHub:\n{erro}"
                self._terminal.erro(mensagem)
                _popup_falha_git(self, "Não foi possível baixar", mensagem)
                log.erro(_ARQ, "_ao_atualizar", "pull falhou", erro)

        p = _em_thread(_atualizar, _concluido, self)
        self._pontes.append(p)

    def _mostrar_historico_sem_repositorio(self):
        painel = getattr(self, "_painel_historico_inline", None)
        if not _qobject_valido(painel):
            return
        lay = painel.layout()
        if lay is None:
            return
        while lay.count():
            item = lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        estado = QLabel(
            "0 versão(ões) — Repositório ainda não inicializado"
        )
        estado.setStyleSheet(
            "font-size:10px; color:#777; padding:8px; background:transparent;"
        )
        lay.addWidget(estado)

    def _atualizar_historico_e_pendentes(self):
        """Atualiza histórico e, em sequência, a lista de commits pendentes."""
        self._commits_pendentes_cache = None
        if _qobject_valido(self._painel_historico_inline):
            self._ao_historico(
                ao_concluir=self._carregar_commits_pendentes
            )
        elif _qobject_valido(self._painel_commits_pendentes):
            self._carregar_commits_pendentes()

    def _ao_push_concluido(self):
        """Recarrega histórico e commits pendentes após qualquer push concluído."""
        self._atualizar_estado_remoto()
        self._atualizar_info()
        self._atualizar_historico_e_pendentes()

    def _ao_historico(self, ao_concluir=None):
        if not self._caminho:
            return
        if not self._git.eh_repositorio_git(self._caminho):
            self._mostrar_historico_sem_repositorio()
            if callable(ao_concluir):
                ao_concluir()
            return
        if self._evento_cancelamento_git is not None:
            self._terminal.aviso(
                "Aguarde o encerramento da operação Git atual."
            )
            return

        caminho = self._caminho
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info("Carregando histórico...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_ao_historico", f"historico de {caminho}")

        def _buscar():
            return self._git.historico(
                caminho,
                limite=30,
                cancel_event=evento,
            )

        def _exibir(versoes):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            if evento.is_set():
                self._terminal.aviso("Carregamento do histórico cancelado.")
                return
            if self._caminho != caminho:
                return
            if versoes is None:
                self._terminal.erro("Erro ao carregar histórico")
                log.erro(_ARQ, "_ao_historico", "historico() retornou None")
                if callable(ao_concluir):
                    ao_concluir()
                return
            self._terminal.info(f"{len(versoes)} versão(ões) encontrada(s)")
            lay = self._painel_historico_inline.layout()
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            painel = _PainelHistoricoVersoes(
                versoes,
                cb_restaurar=self._restaurar,
                cb_apagar=self._apagar_versao,
                parent=self._painel_historico_inline,
            )
            lay.addWidget(painel, 1)
            if callable(ao_concluir):
                ao_concluir()
            elif (
                self._painel_commits_pendentes is not None
                and self._aba_github is not None
                and self._aba_github.currentIndex() == 2
            ):
                self._commits_pendentes_cache = None
                self._carregar_commits_pendentes()
            if (
                self._painel_arquivos_bloqueados is not None
                and self._abas_terminal is not None
                and self._abas_terminal.currentIndex() == 2
            ):
                self._carregar_arquivos_bloqueados()

        p = _em_thread(_buscar, _exibir, self)
        self._pontes.append(p)

    def _restaurar(self, versao: dict):
        hash_v = versao.get("hash_completo", "")
        hash_c = versao.get("hash_curto", "")
        msg_v  = versao.get("mensagem", "")

        if not HenPopup.confirmar(
            "Restaurar versão",
            f"Restaurar para: <b>{msg_v}</b> ({hash_c})?",
            informativo="Alterações não salvas serão perdidas.",
            parent=self,
        ):
            return

        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        self._terminal.info(f"Restaurando versão {hash_c}...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_restaurar", f"checkout {hash_v}")

        def _restaurar():
            return self._git.restaurar_versao(
                self._caminho,
                hash_v,
                cancel_event=evento,
            )

        def _concluido(r):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            erro = getattr(r, "erro", "") or "Erro não informado."
            if evento.is_set() or "operação cancelada" in erro.casefold():
                self._terminal.aviso("Restauração cancelada.")
                return
            if r and r.ok:
                self._terminal.ok("Arquivos restaurados")
                self._atualizar_info()
                self._atualizar_aba_atual()
                log.ok(_ARQ, "_restaurar", "restauração concluída")
            else:
                mensagem = f"Falha ao restaurar a versão {hash_c}:\n{erro}"
                self._terminal.erro(mensagem)
                _popup_falha_git(self, "Não foi possível restaurar", mensagem)
                log.erro(_ARQ, "_restaurar", "restauração falhou", erro)

        p = _em_thread(_restaurar, _concluido, self)
        self._pontes.append(p)

    def _apagar_versao(self, versao: dict, painel_ref=None):
        """
        Remove um commit do histórico local e, se token ativo, do GitHub também.
        Usa git reset --mixed (HEAD) ou git rebase --onto (commits anteriores).
        """
        hash_c = versao.get("hash_curto", "")
        hash_v = versao.get("hash_completo", "")
        msg_v  = versao.get("mensagem", "")

        if not HenPopup.confirmar(
            "⚠  Apagar versão do histórico Git",
            f"Apagar permanentemente o commit <b>{msg_v}</b> ({hash_c})?",
            informativo=(
                "Esta ação reescreve o histórico Git e não pode ser desfeita facilmente.\n"
                "Se houver token ativo, o GitHub também será atualizado com force-push."
            ),
            parent=self,
        ):
            return

        token = config_github().token
        evento = self._iniciar_cancelamento_git()
        if evento is None:
            return
        caminho = self._caminho
        self._terminal.aviso(f"Apagando versão {hash_c} do histórico...")
        self._bloquear_botoes(True)
        log.info(_ARQ, "_apagar_versao", f"apagando {hash_v} em {caminho}")

        def _apagar():
            resultado = self._git.apagar_versao(
                caminho,
                hash_v,
                token,
                cancel_event=evento,
            )
            if (
                token
                and resultado
                and resultado.ok
                and not resultado.saida.startswith(
                    "Commit removido localmente, mas falha"
                )
            ):
                try:
                    from COMPARTILHADO_.versionamento import registrar_push

                    registrar_push(caminho)
                except Exception:
                    log.excecao(
                        _ARQ,
                        "_apagar_versao._apagar",
                        "falha ao registrar o push no CHANGELOG",
                    )
            return resultado

        def _concluido(r):
            self._finalizar_cancelamento_git(evento)
            self._bloquear_botoes(False)
            if not r or not r.ok:
                erro = getattr(r, "erro", "") or "O Git não retornou detalhes."
                if evento.is_set() or "operação cancelada" in erro.casefold():
                    self._terminal.aviso("Remoção da versão cancelada.")
                    return
                if "histórico local foi reescrito" in str(
                    getattr(r, "saida", "")
                ).casefold():
                    self._atualizar_info()
                    self._atualizar_aba_atual()
                    self._ao_historico()
                    self._terminal.erro(erro)
                    return
            if r and r.ok:
                self._terminal.ok(f"Versão {hash_c} removida do histórico")
                if r.saida:
                    self._terminal.aviso(r.saida)
                self._atualizar_info()
                self._atualizar_aba_atual()
                log.ok(_ARQ, "_apagar_versao", f"{hash_c} removido")
                self._ao_historico()
            else:
                erro = getattr(r, "erro", "") or "O Git não retornou detalhes."
                if "head~1" in erro.casefold() or "does not point to a valid commit" in erro.casefold():
                    mensagem = (
                        "Este commit está na raiz do histórico; não existe um commit "
                        "anterior que o painel possa usar como base. Você pode apagar "
                        "todo o histórico Git local e publicar um commit novo, mantendo "
                        "os arquivos do projeto."
                    )
                    resp = HenPopup.escolher(
                        "Não existe versão anterior",
                        mensagem,
                        opcoes=[
                            "Limpar todo o histórico e reenviar",
                            "Cancelar",
                        ],
                        parent=self,
                    )
                    if resp == 0:
                        self._ao_reiniciar_historico_e_reenviar()
                else:
                    mensagem = f"Falha ao apagar a versão {hash_c}:\n{erro}"
                    self._terminal.erro(mensagem)
                    _popup_falha_git(self, "Não foi possível apagar a versão", mensagem)
                log.erro(_ARQ, "_apagar_versao", r.erro)

        p = _em_thread(_apagar, _concluido, self)
        self._pontes.append(p)

    def _ao_fechar_projeto(self):
        if not HenPopup.confirmar("Fechar projeto", "Fechar o projeto atual?", parent=self):
            return
        self._caminho = ""
        self._lbl_projeto.setText("")
        self._lbl_info.setText("")
        self._terminal.info("Projeto fechado")
        log.info(_ARQ, "_ao_fechar_projeto", "projeto fechado")
        if self._cb_fechar_projeto:
            self._cb_fechar_projeto()
