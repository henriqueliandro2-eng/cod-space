# _NUCLEO_.APP/main_window/base.py

"""MainWindowBase — construção da janela, UI raiz e eventos de janela.

Parte do pacote main_window/ — ver main_window/__init__.py.
Gerado a partir da divisão de main_window.py (arquivo único de 4607 linhas).
"""


import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from COMPARTILHADO_.UTILITARIOS.menu_atalhos import RegistroAtalhosMenu
from PySide6.QtWidgets import (
    QMainWindow,

    QWidget,

    QVBoxLayout,

    QHBoxLayout,

    QTabWidget,

    QSplitter,

    QPushButton,

    QMenuBar,

    QMenu,

    QFileDialog,

    QMessageBox,

    QInputDialog,

    QLabel,

    QApplication,

    QProgressBar,

    QDockWidget,

)

from _NUCLEO_.APP.navegador_abas import NavegadorAbas
from _NUCLEO_.APP.editor_host_adapter import LegacyMainWindowEditorHost
from _NUCLEO_.APP.environment_host_adapter import LegacyMainWindowEnvironmentHost
from _NUCLEO_.APP.executable_host_adapter import LegacyMainWindowExecutableHost
from _NUCLEO_.APP.git_host_adapter import LegacyMainWindowGitHost
from _NUCLEO_.APP.shared_venv_host_adapter import LegacyMainWindowSharedVenvHost
from _NUCLEO_.APP.search_host_adapter import LegacyMainWindowSearchHost
from _NUCLEO_.APP.navegador_host_adapter import LegacyMainWindowNavegadorHost
from _NUCLEO_.APP.terminal_host_adapter import LegacyMainWindowTerminalHost
from _NUCLEO_.APP.sac_host_adapter import MainWindowSACHost
from _NUCLEO_.APP.motor_loader import MotorLoader
from _NUCLEO_.APP.intelligence_host_adapter import (
    LegacyMainWindowIntelligenceHost,
)
from _NUCLEO_.APP.painel_abas_inferiores import PainelAbasInferiores
from _NUCLEO_.APP.painel_git_indisponivel import PainelGitIndisponivel
from _NUCLEO_.APP.painel_motor_indisponivel import PainelMotorIndisponivel
from _NUCLEO_.contratos import (
    CapabilityUnavailable,
    MotorFalhou,
    MotorIndisponivel,
)
from PySide6.QtGui import QTextCursor, QPainter, QColor, QBrush, QPainterPath, QRegion, QAction, QKeySequence, QPen
from PySide6.QtCore import QEvent, QRectF
from PySide6.QtCore import (
    QEventLoop,
    Qt,
    QTimer,
    QSize,
    QThread,
    Signal,
    QSettings,
)
from ..tab_widget import TabWidget
from ..terminal_tab_widget import TerminalTabWidget

from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.gerenciador_configurar import config_global
from _NUCLEO_.APP.GerenciadorAbas_AutoSalve import GerenciadorAbas_AutoSalve
from CONFIGURA_ import (
    TITULO_APP,
    ATALHO_NOVO_PROJETO,

    SPLITTER_PRINCIPAL,

    SPLITTER_COL1,

    SPLITTER_COL2,

    COR_MENU_BG,

    COR_MENU_TEXTO,

    COR_MENU_HOVER_BG,

    COR_MENU_HOVER_TEXTO,

    COR_MENU_ITEM,

    COR_MENU_ITEM_HOVER,

    COR_TOOLBAR_TERM_BG,

    COR_BTN_RUN_BG,

    COR_BTN_RUN_HOVER,

    PASTA_PROJETOS,

    PASTA_APPDATA,

    ARQUIVO_CONFIG,

    ARQUIVO_ATALHOS,

    ARQUIVO_TEMA,

    COR_SUCESSO,

    COR_INFO,

    COR_AVISO,

    COR_CINZA_TEXTO,

    BORDA_CONTORNO_UI,

)

from ..barra_aba_topo import BarraTitulo
from ..barra_lateral_direita import BarraLateralDireita


from .painel_card import PainelCard
from .workers import _AnalisadorProjeto, _garantir_hen_no_gitignore, _recarregar_se_necessario
from _NUCLEO_.APP.window_registry import (
    janelas_ativas,
    registrar_janela,
    desregistrar_janela,
)

ARQUIVO_AUTOCOMPLETE = os.path.join(
    os.path.dirname(ARQUIVO_CONFIG), "autocomplete.json"
)


class MainWindowBase(QMainWindow):
    """Construção da janela principal: __init__, montagem da UI e eventos
    nativos de janela (paint, resize/snap, fechar). As demais
    responsabilidades (projeto, abas, busca, terminal/debug, atalhos e
    layout) vêm dos mixins combinados em MainWindow (ver __init__.py)."""

    def __init__(
        self,
        projeto_inicial: str | None = None,
        motores_ativos=None,
        loading_overlay=None,
        ao_progredir: Callable[[str], None] | None = None,
    ):
        inicio_boot = time.perf_counter()
        super().__init__()
        self._hen_inicio_boot = inicio_boot

        self._ao_progredir = ao_progredir if callable(ao_progredir) else None
        self._loading_overlay = loading_overlay
        self._loading_overlay_finalizacao_agendada = False
        self._reportar_progresso("Carregando motores ativos...")
        self._motor_loader = MotorLoader(
            motores_ativos=motores_ativos,
            processar_eventos=self._processar_eventos_sem_input,
            ao_progredir=self._reportar_progresso,
        )
        self._navegador_host = LegacyMainWindowNavegadorHost(self)
        self._environment_host = LegacyMainWindowEnvironmentHost(self)
        self._executable_host = LegacyMainWindowExecutableHost(self)
        self._shared_venv_host = LegacyMainWindowSharedVenvHost(self)
        self._intelligence_host = LegacyMainWindowIntelligenceHost(self)
        self._sac_host = MainWindowSACHost(self)
        self._painel_sac = None
        self._avisos_motores: list[str] = []
        self._motores_instanciados: set[str] = set()
        self._git_disponivel = False
        self._projeto_inicial = projeto_inicial
        self._hen_finalizar_aplicacao = False
        try:
            from LOG_.log import log
            log.info(
                "base.py",
                "__init__",
                f"MainWindow iniciando: projeto={projeto_inicial}",
            )
        except Exception:
            pass

        self.setWindowFlags(Qt.FramelessWindowHint)  # ← MUDANÇA 2: remove barra nativa

        self.setWindowTitle(TITULO_APP)

        self.setWindowIcon(QApplication.instance().windowIcon())

        from ..window_geometry import preparar_janela_adaptativa
        preparar_janela_adaptativa(self)

        self.current_project_path: str | None = None

        # IMP-15b: guarda referência forte às janelas flutuantes (editor
        # destacado). Sem isso, o QWidget top-level (sem parent) é coletado
        # pelo GC do Python assim que _ao_split_solicitado() retorna, e a
        # janela nunca chega a aparecer na tela.
        self._janelas_flutuantes: list = []

        # Guard de loading: impede que abrir_projeto() seja chamado duas vezes
        # ao mesmo tempo (ex.: usuário clica duas vezes em "Recentes").
        self._abrindo_projeto: bool = False
        self._fechando_ide: bool = False

        self._indexador = None

        self._tema = tema_global()

        self._tema.carregar()

        self._config = config_global()

        self._config.carregar()

        self._registro_menu_atalhos = RegistroAtalhosMenu()
        self._reportar_progresso("Construindo interface principal...")
        self._montar_ui()
        self._registrar_resumo_motores()
        if self._motor_loader.dependencias_invalidas():
            QTimer.singleShot(0, self._avisar_dependencias_motores)

        self._gerenciador_abas = GerenciadorAbas_AutoSalve(self.tabs, parent=self)

        self._reportar_progresso("Aplicando tema e configurações...")
        self._tema.aplicar_na_janela(self)

        # IMP-06/12: adiar um frame para o Qt processar o cascade do setStyleSheet

        # antes de repintar o gradiente customizado do FileTree

        QTimer.singleShot(0, lambda: self.painel_arquivos.atualizar_tema(self._tema.dados()))

        self._atalhos = GerenciadorAtalhos(self)
        self._registro_menu_atalhos.conectar(self._atalhos)

        self._atalhos.carregar()
        self._registro_menu_atalhos.atualizar()

        from CONFIGURA_.gerenciador_tarefas import GerenciadorTarefas
        self._tarefas = GerenciadorTarefas(self)

        self._tarefas.carregar_globais()

        self._navegador_abas = NavegadorAbas(self.tabs, self._barra_aba_topo)

        QApplication.instance().installEventFilter(self._navegador_abas)

        # IMP-11: Ctrl+Q — fecha aba ativa com auto-save
        from PySide6.QtGui import QShortcut, QKeySequence
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(
            self._fechar_aba_atual_com_save
        )
        self._config._janela = self

        self._config._aplicar_em_tudo()

        self._tema.iniciar_hot_reload(self)

        self._config.iniciar_hot_reload(self)

        self._reportar_progresso("Finalizando ambiente do editor...")


        self.painel_git.commit_realizado.connect(

            self._atualizar_gutter_pos_commit

        )

        from _NUCLEO_.APP.Atualizar.atualizador import (
            verificar_atualizacao,

        )  # chip de versão na barra

        verificar_atualizacao(self._barra_aba_topo, parent=self)

        # Restaura o layout antes de abrir projeto: o projeto pode mostrar o
        # terminal, então uma restauração posterior não deve escondê-lo nem
        # reaplicar tamanhos zerados sobre os painéis recém-abertos.
        QTimer.singleShot(0, self._iniciar_interface)
        app = QApplication.instance()
        if app is not None:
            registrar_janela(app, self)
        try:
            from LOG_.log import log
            log.info(
                "base.py",
                "__init__",
                "MainWindow construída em "
                f"{(time.perf_counter() - inicio_boot) * 1000:.1f} ms; "
                f"projeto={self._projeto_inicial}",
            )
        except Exception:
            pass

    def _reportar_progresso(self, mensagem: str) -> None:
        """Atualiza o overlay e permite repintura sem despachar entrada do usuário."""
        callback = getattr(self, "_ao_progredir", None)
        overlay = getattr(self, "_loading_overlay", None)
        if callable(callback):
            callback(mensagem)
        elif overlay is not None and not getattr(overlay, "_fechado", False):
            overlay.set_mensagem(mensagem)

        if overlay is not None and not getattr(overlay, "_fechado", False):
            try:
                overlay.repaint()
            except RuntimeError:
                pass
        else:
            return

        app = QApplication.instance()
        if (
            app is not None
            and overlay.isVisible()
            and QThread.currentThread() == app.thread()
        ):
            app.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )

    def _iniciar_interface(self):
        """Restaura o layout salvo antes de abrir o projeto ou o picker."""
        inicio_interface = time.perf_counter()
        self._aplicar_tamanhos_splitter_padrao()
        self._restaurar_layout_paineis()
        if self._projeto_inicial:
            self.abrir_projeto(self._projeto_inicial)
        else:
            self._restaurar_ou_picker()

        # Motores não essenciais entram depois da primeira interface útil.
        QTimer.singleShot(180, self.painel_git.carregar_aba_atual)
        QTimer.singleShot(350, self._carregar_python_picker)
        if self._painel_ia_habilitado:
            QTimer.singleShot(
                700,
                lambda: self._carregar_paineis_inteligencia()
                if self._card_ia.isVisible() else None,
            )
        try:
            from LOG_.log import log
            log.info(
                "base.py",
                "_iniciar_interface",
                "Interface inicial pronta em "
                f"{(time.perf_counter() - inicio_interface) * 1000:.1f} ms; "
                "tempo total da janela "
                f"{(time.perf_counter() - self._hen_inicio_boot) * 1000:.1f} ms",
            )
        except Exception:
            pass

    def _registrar_resumo_motores(self) -> None:
        """Escreve o perfil e o estado dos motores no log da sessão."""
        from LOG_.log import log

        log.info(
            "motor_loader.py",
            "resumo_boot",
            "════════ RESUMO DE MOTORES NO BOOT ════════",
        )
        log.info(
            "motor_loader.py",
            "resumo_boot",
            f"Perfil ativo: {self._motor_loader.perfil}; "
            f"origem: {self._motor_loader.origem_perfil}",
        )
        log.info(
            "motor_loader.py",
            "resumo_boot",
            "Motores selecionados na sessão: "
            + (
                ", ".join(self._motor_loader.motores_solicitados)
                if self._motor_loader.motores_solicitados
                else "(nenhum)"
            ),
        )
        log.info(
            "motor_loader.py",
            "resumo_boot",
            "ATIVO indica motor habilitado no perfil e sem falha; "
            "alguns motores são instanciados sob demanda.",
        )
        for nome, status in self._motor_loader.resumo_diagnostico():
            if status == "ATIVO":
                log.ok("motor_loader.py", "resumo_boot", f"{nome}: {status}")
            elif status.startswith("DESATIVADO"):
                log.info("motor_loader.py", "resumo_boot", f"{nome}: {status}")
            else:
                log.erro("motor_loader.py", "resumo_boot", f"{nome}: {status}")
        log.info(
            "motor_loader.py",
            "resumo_boot",
            "════════ FIM DO RESUMO DE MOTORES ════════",
        )

    def _processar_eventos_sem_input(self) -> None:
        """Mantém repaint e mensagens do SO sem despachar cliques durante o boot."""
        from PySide6.QtCore import QEventLoop, QThread

        app = QApplication.instance()
        if app is None or QThread.currentThread() != app.thread():
            return
        app.processEvents(
            QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        )

    def _carregar_motor(self, nome: str):
        """Carrega um motor do perfil, registrando estados não disponíveis."""
        try:
            return self._motor_loader.carregar_motor(nome)
        except MotorIndisponivel as exc:
            self._avisos_motores.append(str(exc))
            return exc

    def _criar_painel_executavel(self):
        """Cria o painel de build no núcleo quando EXECUTAVEL está habilitado."""
        if not self._motor_loader.motor_ativo("EXECUTAVEL"):
            return None
        try:
            modulo = self._motor_loader.carregar_modulo(
                "EXECUTAVEL", "painel_executavel"
            )
            painel = modulo.PainelExecutavel(host=self._executable_host)
            return painel
        except MotorIndisponivel as exc:
            self._avisos_motores.append(str(exc))
            return None
        except Exception as exc:
            self._registrar_falha_inicializacao_motor("EXECUTAVEL", exc)
            return None

    def _criar_placeholder_painel(self, titulo: str, mensagem: str) -> QLabel:
        label = QLabel(f"{titulo}\n\n{mensagem}")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet("color: #9aa5a0; padding: 18px;")
        return label

    def _preparar_paineis_inteligencia(self, tema: dict) -> None:
        """Cria somente placeholders; IA e HenTree carregam quando necessários."""
        del tema
        self._painel_ia_habilitado = self._motor_loader.motor_ativo(
            "INTELIGENCIA_ARTIFICIAL"
        )
        self._paineis_ia_carregados = False
        self._painel_ia_ativo = False
        self._painel_hen_real = None
        self.painel_ia = (
            self._criar_placeholder_painel(
                "Inteligência Artificial", "Carregará ao abrir este painel."
            )
            if self._painel_ia_habilitado
            else PainelMotorIndisponivel(
                "Inteligência Artificial",
                "Motor desativado no perfil ativo.",
            )
        )
        self._placeholder_ia = self.painel_ia
        self.painel_hen = (
            self._criar_placeholder_painel(
                "HenTree", "Carregará quando esta aba for selecionada."
            )
            if self._painel_ia_habilitado
            else None
        )

    def _carregar_paineis_inteligencia(self) -> bool:
        """Inicializa IA/HenTree após a janela estar responsiva ou sob demanda."""
        if self._paineis_ia_carregados:
            return self._painel_ia_ativo
        self._paineis_ia_carregados = True
        if not self._painel_ia_habilitado:
            return False
        inicio = time.perf_counter()

        classe_ia = self._carregar_motor("INTELIGENCIA_ARTIFICIAL")
        if not isinstance(classe_ia, type):
            self.painel_ia = PainelMotorIndisponivel(
                "Inteligência Artificial", str(classe_ia)
            )
        else:
            try:
                self.painel_ia = classe_ia(
                    tema=tema_global().dados(),
                    host=self._intelligence_host,
                )
                self.painel_ia.configuracoes_solicitadas.connect(
                    self._abrir_configuracoes_ia
                )
                self._painel_ia_ativo = True
                self._registrar_motor_ativo("INTELIGENCIA_ARTIFICIAL")
            except Exception as exc:
                falha = self._registrar_falha_inicializacao_motor(
                    "INTELIGENCIA_ARTIFICIAL", exc
                )
                self.painel_ia = PainelMotorIndisponivel(
                    "Inteligência Artificial", str(falha)
                )

        if self._painel_ia_ativo:
            try:
                classe_hen = self._motor_loader.carregar_modulo(
                    "INTELIGENCIA_ARTIFICIAL", "HenTree"
                ).PainelHen
                self._painel_hen_real = classe_hen()
                self.painel_hen = self._painel_hen_real
                self.painel_hen.arquivo_selecionado.connect(
                    self._abrir_arquivo_via_inteligencia_host
                )
                self.painel_hen.zerar_ia_solicitado.connect(
                    self.painel_ia.zerar_estado_ia
                )
            except Exception as exc:
                from LOG_.log import log
                log.erro(
                    "motor_loader.py",
                    "INTELIGENCIA_ARTIFICIAL.HenTree",
                    f"falha ao inicializar HenTree: {exc!r}",
                )
                self.painel_hen = PainelMotorIndisponivel(
                    "HenTree",
                    f"Não foi possível inicializar a árvore .hen: {exc}",
                )

        if self.painel_ia is not self._placeholder_ia:
            layout = getattr(getattr(self, "_card_ia", None), "layout", lambda: None)()
            if layout is not None:
                layout.replaceWidget(self._placeholder_ia, self.painel_ia)
                self._placeholder_ia.setParent(None)
                self._placeholder_ia.deleteLater()
            self._placeholder_ia = self.painel_ia

        self._intelligence_host.anexar_paineis(
            painel_ia=self.painel_ia if self._painel_ia_ativo else None,
            painel_hen=self._painel_hen_real,
        )
        self._intelligence_host.set_project(
            getattr(self, "current_project_path", None)
        )
        self._sincronizar_contexto_ia_arquivo()

        if self._painel_ia_ativo:
            self._barra_lateral_direita.conectar_painel_ia(self.painel_ia)
            self._barra_lateral_direita.set_ia_visivel(
                bool(getattr(self, "_card_ia", None) and self._card_ia.isVisible())
            )
        self._log_duracao_painel("INTELIGENCIA_ARTIFICIAL + HenTree", inicio)
        return self._painel_ia_ativo

    def _abrir_configuracoes_ia(self) -> None:
        """Abre as configurações globais da IA no painel inferior."""
        self.terminal_tabs.abrir_aba_configuracoes_ia(self.painel_ia)

    def _carregar_painel_executavel_lazy(self):
        inicio = time.perf_counter()
        painel = self._criar_painel_executavel()
        if painel is None:
            self._log_duracao_painel("EXECUTAVEL", inicio)
            raise RuntimeError("O motor EXECUTAVEL não pôde ser inicializado.")
        self._registrar_motor_ativo("EXECUTAVEL")
        self._log_duracao_painel("EXECUTAVEL", inicio)
        return painel

    def _carregar_painel_hentree_lazy(self):
        if not self._carregar_paineis_inteligencia():
            raise RuntimeError("O painel de IA não está disponível.")
        if not isinstance(self._painel_hen_real, QWidget):
            raise RuntimeError("O painel HenTree não pôde ser inicializado.")
        return self._painel_hen_real

    def _carregar_painel_sac_lazy(self):
        inicio = time.perf_counter()
        classe_sac = self._carregar_motor("SAC")
        if not isinstance(classe_sac, type):
            self._log_duracao_painel("SAC", inicio)
            raise RuntimeError(str(classe_sac))
        try:
            self._painel_sac = classe_sac(host=self._sac_host)
        except Exception as exc:
            falha = self._registrar_falha_inicializacao_motor("SAC", exc)
            self._log_duracao_painel("SAC", inicio)
            raise RuntimeError(str(falha)) from exc
        self._registrar_motor_ativo("SAC")
        self.painel_git.commit_realizado.connect(
            self._sac_host.notificar_commit
        )
        self._log_duracao_painel("SAC", inicio)
        return self._painel_sac

    @staticmethod
    def _log_duracao_painel(nome: str, inicio: float) -> None:
        try:
            from LOG_.log import log
            log.info(
                "base.py",
                "carregamento_lazy",
                f"{nome} carregado em {(time.perf_counter() - inicio) * 1000:.1f} ms",
            )
        except Exception:
            pass

    def _carregar_python_picker(self) -> bool:
        """Adia o motor de ambiente até a janela principal estar responsiva."""
        if self._python_picker_carregado:
            return self._python_picker_disponivel
        self._python_picker_carregado = True
        if not self._python_picker_habilitado:
            return False

        inicio = time.perf_counter()
        try:
            HenPythonPicker = self._motor_loader.carregar_modulo(
                "AMBIENTE_python", "hen_python_picker"
            ).HenPythonPicker
            widget = HenPythonPicker(host=self._environment_host)
            self._registrar_motor_ativo("AMBIENTE_python")
            self._python_picker_disponivel = True
        except MotorIndisponivel as exc:
            self._avisos_motores.append(str(exc))
            widget = self._criar_placeholder_painel(
                "Ambiente Python", f"Motor indisponível: {exc}"
            )
        except Exception as exc:
            falha = self._registrar_falha_inicializacao_motor(
                "AMBIENTE_python", exc
            )
            widget = self._criar_placeholder_painel(
                "Ambiente Python", str(falha)
            )

        antigo = self._python_picker
        barra = self.statusBar()
        barra.removeWidget(antigo)
        barra.insertPermanentWidget(1, widget)
        antigo.deleteLater()
        self._python_picker = widget
        atualizar_projeto = getattr(widget, "set_projeto", None)
        if callable(atualizar_projeto) and self.current_project_path:
            atualizar_projeto(self.current_project_path)
        self._log_duracao_painel("AMBIENTE_python", inicio)
        return self._python_picker_disponivel

    def _abrir_arquivo_via_inteligencia_host(self, caminho: str) -> None:
        resultado = self._intelligence_host.open_file(caminho)
        if isinstance(resultado, CapabilityUnavailable):
            self.statusBar().showMessage(resultado.message, 7000)

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ):
        """Ponto público do núcleo para anexar contexto ao chat da IA."""
        return self._intelligence_host.anexar_contexto_chat(
            tipo,
            titulo,
            caminho=caminho,
            linhas=linhas,
            conteudo=conteudo,
            focar_input=focar_input,
        )

    def _anexar_saida_terminal_chat(self, conteudo: str, titulo: str) -> None:
        resultado = self.anexar_contexto_chat(
            "terminal",
            titulo,
            conteudo=conteudo,
            focar_input=True,
        )
        if isinstance(resultado, CapabilityUnavailable):
            self.statusBar().showMessage(resultado.message, 7000)

    def _conectar_editor_contexto_ia(self, editor) -> None:
        if getattr(editor, "_contexto_chat_conectado", False):
            return
        editor._contexto_chat_conectado = True
        for nome_sinal in ("cursorPositionChanged", "selectionChanged"):
            sinal = getattr(editor, nome_sinal, None)
            conectar = getattr(sinal, "connect", None)
            if callable(conectar):
                conectar(self._sincronizar_contexto_ia_arquivo)

    def _sincronizar_contexto_ia_arquivo(self, *_args) -> None:
        if not getattr(self, "_painel_ia_ativo", False):
            return
        editor = self.tabs.get_current_editor()
        caminho = getattr(editor, "file_path", None) if editor is not None else None
        linhas = None
        conteudo = None
        if editor is not None:
            cursor = editor.textCursor()
            if cursor.hasSelection():
                from PySide6.QtGui import QTextCursor

                inicio = QTextCursor(cursor)
                inicio.setPosition(cursor.selectionStart())
                fim = QTextCursor(cursor)
                fim.setPosition(cursor.selectionEnd())
                linha_inicio = inicio.blockNumber() + 1
                linha_fim = fim.blockNumber() + 1
                if (
                    cursor.selectionEnd() > cursor.selectionStart()
                    and fim.positionInBlock() == 0
                ):
                    linha_fim = max(linha_inicio, linha_fim - 1)
                linhas = (linha_inicio, linha_fim)
                conteudo = cursor.selectedText().replace("\u2029", "\n")
        self._intelligence_host.set_active_file_context(
            caminho, lines=linhas, content=conteudo
        )

    def _registrar_motor_ativo(self, nome: str) -> None:
        self._motor_loader.marcar_ativo(nome)
        self._motores_instanciados.add(nome)

    def _registrar_falha_inicializacao_motor(self, nome: str, erro: Exception):
        motivo = f"falha durante a inicialização: {erro!r}"
        _LOGGER = None
        try:
            from LOG_.log import log as _LOGGER
            _LOGGER.erro("motor_loader.py", nome, motivo)
        except Exception:
            pass
        falha = MotorFalhou(nome, motivo, erro)
        self._avisos_motores.append(str(falha))
        self._motor_loader.marcar_falhou(nome, motivo)
        return falha

    def _notificar_sac_arquivo_salvo(self, caminho: str) -> None:
        self._sac_host.ao_arquivo_salvo(caminho)

    def _avisar_dependencias_motores(self) -> None:
        bloqueios = self._motor_loader.dependencias_invalidas()
        if not bloqueios:
            return
        mensagens = [
            f"{motor} bloqueado: depende de {', '.join(dependencias)}"
            for motor, dependencias in bloqueios.items()
        ]
        mensagem = "Perfil de motores inválido. " + "; ".join(mensagens)
        try:
            from LOG_.log import log
            log.aviso("motor_loader.py", "_avisar_dependencias_motores", mensagem)
        except Exception:
            pass
        self.statusBar().showMessage(mensagem, 12000)

    # ⚠️  função grande (99 linhas)

    def _aplicar_tema_pendente_aba(self, *_args) -> None:
        """Aplica o tema diferido quando uma aba de editor se torna ativa."""
        editor = self.tabs.get_current_editor()
        tema = getattr(editor, "_tema_pendente", None)
        if tema is None or not hasattr(editor, "atualizar_tema"):
            return
        editor.atualizar_tema(tema)
        delattr(editor, "_tema_pendente")

    def restaurar_padroes(self) -> None:
        """

        Restaura tema, configurações, atalhos e núcleo ao padrão de fábrica
        e recarrega cada um.

        A cópia de fábrica é lida direto de CONFIGURA_/ (fonte de verdade
        do projeto) através de appdata.restaurar_padrao() — nunca de uma
        cópia pré-extraída em AppData/. Assim o botão sempre reflete a
        versão de fábrica atual, mesmo depois de uma atualização da IDE.
        Único caminho de código para restaurar padrões — o mesmo usado por
        GerenciadorAppData.restaurar_padrao() quando chamado isoladamente.

        """

        from COMPARTILHADO_.APPDATA import appdata
        from LOG_.log import log

        # componente → rótulo de exibição
        componentes = {
            "tema": "tema",
            "configurar": "configurar.json",
            "atalhos": "atalhos.json",
        }

        restaurados: list[str] = []

        erros: list[str] = []

        for componente, rotulo in componentes.items():
            if appdata.restaurar_padrao(componente):
                restaurados.append(rotulo)
            else:
                erros.append(rotulo)

        if not restaurados and not erros:
            self.statusBar().showMessage(

                "⚠️  Nada para restaurar.", 6000

            )

            return

        # Recarrega cada gerenciador que teve seu arquivo restaurado

        if "tema" in restaurados:
            from CONFIGURA_.gerenciador_tema import tema_global
            t = tema_global()

            if t.carregar():
                t.aplicar_na_janela(self)

        if "configurar.json" in restaurados:
            from CONFIGURA_.gerenciador_configurar import config_global
            c = config_global()

            c.carregar()

            c._aplicar_em_tudo()

        if "atalhos.json" in restaurados:
            if hasattr(self, "_atalhos"):
                self._atalhos.carregar()

        msg_ok = (

            f"✅ Padrões restaurados: {', '.join(restaurados)}" if restaurados else ""

        )

        msg_err = f"  ⚠️ Falhas: {', '.join(erros)}" if erros else ""

        self.statusBar().showMessage((msg_ok + msg_err).strip(), 8000)

        log.ok(

            "main_window.py",

            "restaurar_padroes",

            f"concluído — ok={restaurados} err={erros}",

        )

    def _sobre(self):
        QMessageBox.information(self, "Sobre", f"{TITULO_APP} v1.0")

    # ══════════════════════════════════════════════════════════════════

    # UI

    # ══════════════════════════════════════════════════════════════════

    # ⚠️  função grande (377 linhas) | except genérico vazio

    def _registrar_acao_menu_atalho(
        self, action, rotulo_base: str, acao_id: str, fallback: str = ""
    ):
        """Vincula o rótulo de uma ação de menu ao cache ativo de atalhos."""
        return self._registro_menu_atalhos.registrar(
            action, rotulo_base, acao_id, fallback
        )

    def _montar_ui(self): # Widget raiz: divide horizontalmente em [conteúdo principal | barra lateral]
        widget_raiz = QWidget()

        self.setCentralWidget(widget_raiz)

        # Margem da janela expõe o paintEvent como borda visível.
        # Valor inicial; aplicar_bordas_paineis() atualiza em runtime.
        _larg_ini = int(self._config.obter("ui", "borda_larg", 2))
        self.setContentsMargins(_larg_ini, _larg_ini, _larg_ini, _larg_ini)

        layout_raiz = QHBoxLayout(widget_raiz)

        layout_raiz.setContentsMargins(0, 0, 0, 0)

        layout_raiz.setSpacing(0)

        # ── Coluna esquerda/central: barra título + splitters ─────────

        widget_principal = QWidget()

        layout = QVBoxLayout(widget_principal)

        layout.setContentsMargins(0, 0, 0, 0)

        layout.setSpacing(0)

        # ── MUDANÇA 3: barra de título customizada no topo ────────────

        self._barra_aba_topo = BarraTitulo(janela=self)

        layout.addWidget(self._barra_aba_topo)

        # ─────────────────────────────────────────────────────────────

        tema = tema_global().dados()

        splitter_principal = QSplitter(Qt.Horizontal)

        splitter_principal.setHandleWidth(1)
        splitter_principal.setChildrenCollapsible(False)
        splitter_principal.setStyleSheet("QSplitter::handle { background: transparent; }")

        self._splitter_principal = splitter_principal

        layout.addWidget(splitter_principal)

        layout_raiz.addWidget(widget_principal)

        # ── Barra lateral direita: colada na borda direita da janela ──

        self._barra_lateral_direita = BarraLateralDireita(janela=self)

        layout_raiz.addWidget(self._barra_lateral_direita)

        # Injeta referência na barra de título para sincronizar tema e double-click

        self._barra_aba_topo.injetar_barra_lateral(self._barra_lateral_direita)

        self._preparar_paineis_inteligencia(tema_global().dados())

        # ── COLUNA 1: menu lateral + arquivos + git ───────────────────

        from CONFIGURA_.gerenciador_tema import tema_global as _tg
        _cor_esq = _tg().cor("interface.fundo_painel_esquerdo", "#0C1A0C")

        coluna_esquerda = PainelCard(_cor_esq)
        coluna_esquerda.setMinimumWidth(180)

        self._coluna_esquerda = coluna_esquerda

        layout_esquerda = coluna_esquerda._layout

        menu_lateral = QMenuBar()

        menu_lateral.setStyleSheet(f"""

            QMenuBar {{

                background-color: {COR_MENU_BG};

                color: {COR_MENU_TEXTO};

            }}

            QMenuBar::item:selected {{

                background-color: {COR_MENU_HOVER_BG};

                color: {COR_MENU_HOVER_TEXTO};

            }}

            QMenu {{

                background-color: {COR_MENU_BG};

                color: {COR_MENU_ITEM};

            }}

            QMenu::item:selected {{

                background-color: {COR_MENU_ITEM_HOVER};

            }}

            QMenu::separator {{

                height: 1px; background: #222; margin: 2px 8px;

            }}

        """)

        arquivo = QMenu("Arquivo")

        self._registrar_acao_menu_atalho(
            arquivo.addAction("Janela Inicial", self.abrir_janela_inicial),
            "Janela Inicial",
            "ide::NovoProjeto",
        )
        self._registrar_acao_menu_atalho(
            arquivo.addAction("Abrir Projeto", self.abrir_projeto),
            "Abrir Projeto",
            "ide::AbrirProjeto",
        )
        self._registrar_acao_menu_atalho(
            arquivo.addAction("Abrir Arquivo", self.abrir_arquivo),
            "Abrir Arquivo",
            "editor::AbrirArquivo",
        )
        self._registrar_acao_menu_atalho(
            arquivo.addAction("Salvar", self.salvar_arquivo),
            "Salvar",
            "editor::SalvarArquivo",
        )

        arquivo.addSeparator()

        arquivo.addAction("Pasta de dados hen", self._abrir_pasta_appdata)

        arquivo.addSeparator()

        arquivo.addAction("Sair", self.close)

        editar = QMenu("Editar")

        self._registrar_acao_menu_atalho(
            editar.addAction("Desfazer", self.desfazer),
            "Desfazer",
            "editor::Desfazer",
        )
        self._registrar_acao_menu_atalho(
            editar.addAction("Refazer", self.refazer),
            "Refazer",
            "editor::Refazer",
        )

        editar.addSeparator()

        for rotulo, acao_id, metodo in (
            ("Recortar", "editor::Recortar", self.recortar),
            ("Copiar", "editor::Copiar", self.copiar),
            ("Colar", "editor::Colar", self.colar),
            ("Selecionar Tudo", "editor::SelecionarTudo", self.selecionar_tudo),
        ):
            self._registrar_acao_menu_atalho(
                editar.addAction(rotulo, metodo), rotulo, acao_id
            )

        editar.addSeparator()

        for rotulo, acao_id, metodo in (
            ("Ir para Linha", "editor::IrParaLinha", self.ir_para_linha_dialogo),
            ("Ir para Início", "editor::IrParaInicio", self.ir_para_inicio),
            ("Ir para Fim", "editor::IrParaFim", self.ir_para_fim),
        ):
            self._registrar_acao_menu_atalho(
                editar.addAction(rotulo, metodo), rotulo, acao_id
            )

        editar.addSeparator()

        for rotulo, acao_id, metodo in (
            ("Comentar/Descomentar", "editor::ComentarLinha", self.comentar_linha),
            ("Duplicar Linha", "editor::DuplicarLinha", self.duplicar_linha),
            ("Deletar Linha", "editor::DeletarLinha", self.deletar_linha),
            ("Mover Linha Acima", "editor::MoverLinhaParaCima", self.mover_linha_cima),
            ("Mover Linha Abaixo", "editor::MoverLinhaParaBaixo", self.mover_linha_baixo),
        ):
            self._registrar_acao_menu_atalho(
                editar.addAction(rotulo, metodo), rotulo, acao_id
            )

        editar.addSeparator()

        for rotulo, acao_id, metodo in (
            ("Buscar", "busca::AbrirBarra", self.abrir_busca),
            ("Buscar e Substituir", "busca::AbrirSubstituicao", self.abrir_substituicao),
            ("Buscar no Projeto", "busca::BuscarNoProjeto", self.buscar_no_projeto),
        ):
            self._registrar_acao_menu_atalho(
                editar.addAction(rotulo, metodo), rotulo, acao_id
            )

        editar.addSeparator()

        for rotulo, acao_id, metodo in (
            ("Recolher Bloco", "editor::RecolherBloco", self.recolher_bloco),
            ("Expandir Bloco", "editor::ExpandirBloco", self.expandir_bloco),
            ("Recolher Tudo", "editor::RecolherTudo", self.recolher_tudo),
            ("Expandir Tudo", "editor::ExpandirTudo", self.expandir_tudo),
        ):
            self._registrar_acao_menu_atalho(
                editar.addAction(rotulo, metodo), rotulo, acao_id
            )

        executar = QMenu("Executar")

        self._registrar_acao_menu_atalho(
            executar.addAction("Executar", self.executar_codigo),
            "Executar",
            "editor::ExecutarCodigo",
        )
        self._registrar_acao_menu_atalho(
            executar.addAction("Novo Terminal", self.novo_terminal),
            "Novo Terminal",
            "terminal::NovoTerminal",
        )
        self._registrar_acao_menu_atalho(
            executar.addAction("Alternar Terminal", self.alternar_terminal),
            "Alternar Terminal",
            "terminal::AlternarVisibilidade",
        )

        self._registrar_acao_menu_atalho(
            executar.addAction("Limpar Terminal", self.limpar_terminal_ativo),
            "Limpar Terminal",
            "terminal::LimparTerminal",
        )

        visualizar = QMenu("Visualizar")

        self._registrar_acao_menu_atalho(
            visualizar.addAction("Tela Cheia", self.alternar_tela_cheia),
            "Tela Cheia",
            "ide::TelaCheia",
        )

        self._acao_painel_arquivos = visualizar.addAction(
            "Árvore de Arquivos",
            self.alternar_painel_arquivos,
        )
        self._registrar_acao_menu_atalho(
            self._acao_painel_arquivos,
            "Árvore de Arquivos",
            "ide::AlternarPainelArquivos",
        )

        self._acao_painel_arquivos.setCheckable(True)

        self._acao_painel_arquivos.setChecked(True)

        self._acao_painel_git = visualizar.addAction(
            "Painel Inferior", self.alternar_painel_git
        )
        self._registrar_acao_menu_atalho(
            self._acao_painel_git,
            "Painel Inferior",
            "ide::AlternarPainelGit",
        )

        self._acao_painel_git.setCheckable(True)

        self._acao_painel_git.setChecked(True)

        self._registrar_acao_menu_atalho(
            visualizar.addAction("Painel de IA", self.alternar_painel_ia),
            "Painel de IA",
            "ide::AlternarPainelIA",
        )
        self._registrar_acao_menu_atalho(
            visualizar.addAction("Navegador", self.abrir_navegador),
            "Navegador",
            "navegador::AbrirNavegador",
        )

        for rotulo, acao_id, metodo in (
            ("Aumentar Fonte", "editor::AumentarFonte", self.aumentar_fonte),
            ("Diminuir Fonte", "editor::DiminuirFonte", self.diminuir_fonte),
            ("Resetar Fonte", "editor::ResetarFonte", self.resetar_fonte),
        ):
            self._registrar_acao_menu_atalho(
                visualizar.addAction(rotulo, metodo), rotulo, acao_id
            )

        # ── Menu "Projeto": ações específicas do projeto aberto ────────────
        # (Tarefas Globais fica aqui por afinidade com Tarefas do Projeto,
        # ainda que seja compartilhada entre projetos.)

        projeto = QMenu("Projeto")

        _act_tarefas_proj = QAction("Tarefas do Projeto", self)

        _act_tarefas_proj.triggered.connect(self.abrir_tarefas_projeto)

        projeto.addAction(_act_tarefas_proj)
        self._registrar_acao_menu_atalho(
            _act_tarefas_proj,
            "Tarefas do Projeto",
            "ide::AbrirTarefasDoProjeto",
        )

        _act_tarefas_glob = QAction("Tarefas Globais", self)

        _act_tarefas_glob.triggered.connect(self.abrir_tarefas)

        projeto.addAction(_act_tarefas_glob)
        self._registrar_acao_menu_atalho(
            _act_tarefas_glob,
            "Tarefas Globais",
            "ide::AbrirTarefasGlobais",
        )

        projeto.addSeparator()

        self._registrar_acao_menu_atalho(
            projeto.addAction("Criar Venv", self.tarefa_criar_venv),
            "Criar Venv",
            "tarefa::CriarVenv",
        )
        self._registrar_acao_menu_atalho(
            projeto.addAction("Ativar Venv/Pip", self.tarefa_ativar_venv),
            "Ativar Venv/Pip",
            "tarefa::AtivarVenvAtualizarPip",
        )

        projeto.addSeparator()

        self._registrar_acao_menu_atalho(
            projeto.addAction("Painel de Erros", self.abrir_painel_erros),
            "Painel de Erros",
            "ide::AbrirPainelErros",
        )

        # ── Menu "Configurações": ajustes da IDE, valem para todo projeto ──
        # Antes vinham misturados no menu "Projeto", apesar de não serem
        # específicos de projeto nenhum (Ctrl+3 a Ctrl+9).

        configuracoes = QMenu("Configurações")

        self._registrar_acao_menu_atalho(
            configuracoes.addAction(
                "Tema", self.abrir_arquivo_configuracoes
            ),
            "Tema",
            "ide::AbrirArquivoConfiguracoes",
        )

        for rotulo, acao_id, metodo in (
            (
                "Editar Atalhos",
                "ide::AbrirArquivoAtalhos",
                self.abrir_arquivo_atalhos,
            ),
            (
                "Config do Editor",
                "ide::AbrirEditorConfig",
                self.abrir_configurar,
            ),
            ("Autocomplete", "ide::AbrirAutoComplete", self.abrir_autocomplete),
            (
                "Configuração do Núcleo",
                "ide::AbrirArquivoNucleo",
                self.abrir_nucleo_config,
            ),
            ("Executores", "ide::AbrirExecutores", self.abrir_executores),
        ):
            self._registrar_acao_menu_atalho(
                configuracoes.addAction(rotulo, metodo), rotulo, acao_id
            )
        self._registrar_acao_menu_atalho(
            configuracoes.addAction(
                "Executável", lambda: self.abrir_executavel_config("executavel")
            ),
            "Executável",
            "ide::AbrirArquivoExecutavel",
        )

        configuracoes.addSeparator()

        configuracoes.addAction(

            "⚙ Restaurar Padrões", self.restaurar_padroes)

        visualizar.addSeparator()

        visualizar.addAction("Picker", self._abrir_picker_dialog)

        ajuda = QMenu("Ajuda")

        ajuda.addAction("Sobre", self._sobre)

        self._registrar_acao_menu_atalho(
            ajuda.addAction("Ver Atalhos", self.abrir_arquivo_atalhos),
            "Ver Atalhos",
            "ide::AbrirArquivoAtalhos",
        )

        from COMPARTILHADO_.UTILITARIOS.hen_context_menu import aplicar_estilo_menu
        for _m in [arquivo, editar, executar, visualizar, projeto, configuracoes, ajuda]:
            aplicar_estilo_menu(_m)

        self._barra_aba_topo.injetar_menus(

            [arquivo, editar, executar, visualizar, projeto, configuracoes, ajuda]

        )

        splitter_col1 = QSplitter(Qt.Vertical)

        splitter_col1.setHandleWidth(6)

        self._splitter_col1 = splitter_col1

        self._git_host = LegacyMainWindowGitHost(self)
        painel_git_widget = None
        git_habilitado = self._motor_loader.motor_ativo("GITS")
        classe_git = (
            self._carregar_motor("GITS") if git_habilitado else None
        )
        if isinstance(classe_git, type):
            try:
                painel_git_widget = classe_git(
                    tema=tema, host=self._git_host
                )
                self._registrar_motor_ativo("GITS")
            except Exception as exc:
                falha = self._registrar_falha_inicializacao_motor("GITS", exc)
                painel_git_widget = PainelGitIndisponivel(str(falha))
        elif git_habilitado:
            painel_git_widget = PainelGitIndisponivel(str(classe_git))

        painel_executavel = None
        placeholder_executavel = None
        paineis_inferiores = []
        if painel_git_widget is not None:
            paineis_inferiores.append(
                ("Git", "fa5b.git-alt", painel_git_widget)
            )
        if self._motor_loader.motor_ativo("EXECUTAVEL"):
            placeholder_executavel = self._criar_placeholder_painel(
                "Executável", "Carregará quando esta aba for aberta."
            )
            paineis_inferiores.append(
                (
                    "Executável",
                    "mdi.package-variant-closed",
                    placeholder_executavel,
                )
            )
        if (
            self._painel_ia_habilitado
            and self.painel_hen is not None
        ):
            paineis_inferiores.append(
                ("HenTree", "mdi.folder", self.painel_hen)
            )

        placeholder_sac = None
        self._painel_sac = None
        if self._motor_loader.motor_ativo("SAC"):
            placeholder_sac = self._criar_placeholder_painel(
                "SAC", "Carregará quando esta aba for aberta."
            )
            paineis_inferiores.append(
                ("SAC", "mdi.hexagon", placeholder_sac)
            )

        self.painel_git = PainelAbasInferiores(
            paineis_inferiores,
            painel_git=painel_git_widget,
            painel_executavel=painel_executavel,
            host_git=self._git_host,
            rotulos_exibicao={
                "Executável": "Exec",
                "HenTree": "IATree",
            },
        )
        self.painel_abas_inferiores = self.painel_git
        self._git_disponivel = self.painel_git.disponivel
        self.painel_git.abrir_executavel_config.connect(
            self.abrir_executavel_config
        )
        if placeholder_executavel is not None:
            self.painel_git.registrar_fabrica_lazy(
                "Executável", self._carregar_painel_executavel_lazy
            )
        if self._painel_ia_habilitado and self.painel_hen is not None:
            self.painel_git.registrar_fabrica_lazy(
                "HenTree", self._carregar_painel_hentree_lazy
            )
        if placeholder_sac is not None:
            self.painel_git.registrar_fabrica_lazy(
                "SAC", self._carregar_painel_sac_lazy
            )

        from _NUCLEO_.FILE_TREE import PainelArquivos

        self.painel_arquivos = PainelArquivos(tema=tema, host=self)
        self._barra_esquerda = self.painel_arquivos._barra_esquerda
        self._barra_aba_topo.injetar_painel_arquivos(self.painel_arquivos)
        self._barra_esquerda.menu_clicado.connect(
            self._barra_aba_topo._abrir_menu
        )
        self._barra_esquerda.recentes_clicado.connect(
            self._barra_aba_topo._abrir_menu_recentes
        )
        self._barra_esquerda.projeto_clicado.connect(
            self._abrir_pasta_projeto_no_explorer
        )
        self.painel_arquivos.executar_arquivo.connect(
            self._executar_arquivo_do_tree
        )
        self.painel_arquivos.arquivo_clicado_simples.connect(
            self._ao_clique_simples_arvore
        )
        splitter_col1.addWidget(self.painel_arquivos)
        if splitter_col1.count() > 0:
            splitter_col1.setCollapsible(0, False)
        self.painel_arquivos.setMinimumHeight(32)

        splitter_col1.addWidget(self.painel_git)
        if splitter_col1.count() > 1:
            splitter_col1.setCollapsible(1, False)

        from ..window_geometry import tamanhos_splitter_para_janela
        splitter_col1.setSizes(
            tamanhos_splitter_para_janela(
                self,
                splitter_col1,
                SPLITTER_COL1,
                (0.74, 0.26),
                horizontal=False,
            )
        )

        layout_esquerda.addWidget(splitter_col1)

        splitter_principal.addWidget(coluna_esquerda)

        # Overlay ┐ criado DEPOIS de todos os filhos para ficar acima de tudo

        # topo   = posição Y real da base do _barra_esquerda (botão "— projeto —")

        #          dentro da coluna_esquerda — é exatamente onde a árvore/scrollbar começa

        # limite = posição Y real da base do painel_arquivos dentro da coluna_esquerda

        if self._barra_esquerda is not None:
            def _topo_abaixo_botao():
                from PySide6.QtCore import QPoint
                pos = self._barra_esquerda.mapTo(
                    coluna_esquerda,
                    QPoint(0, self._barra_esquerda.height()),
                )
                return pos.y()

            def _limite_base_arquivos():
                from PySide6.QtCore import QPoint
                pos = self.painel_arquivos.mapTo(
                    coluna_esquerda,
                    QPoint(0, self.painel_arquivos.height()),
                )
                return pos.y()

            coluna_esquerda.ativar_curva_esquerda(
                obter_limite_y=_limite_base_arquivos,
                obter_topo_y=_topo_abaixo_botao,
            )
            splitter_col1.splitterMoved.connect(
                lambda *_: coluna_esquerda._curva_overlay.update()
            )

        # ── COLUNA 2: editor + terminal ───────────────────────────────

        splitter_col2 = QSplitter(Qt.Vertical)

        splitter_col2.setHandleWidth(6)

        self._splitter_col2 = splitter_col2

        from _NUCLEO_.APP.barra_buscas import BarraCentral, MODO_ARQUIVO
        self._barra_central = BarraCentral(self)

        _cor_cen = _tg().cor("interface.fundo_painel_central", "#0A1210")

        coluna_central = PainelCard(_cor_cen)

        layout_central = coluna_central._layout

        self._editor_host = LegacyMainWindowEditorHost(self)
        self._terminal_host = LegacyMainWindowTerminalHost(self)
        self.tabs = TabWidget(
            editor_host=self._editor_host,
            motor_loader=self._motor_loader,
        )

        self.tabs.project_path = self.current_project_path

        self.tabs.navegar_para_arquivo.connect(self._ao_navegar_outline)

        # DEPOIS

        self._barra_aba_topo.injetar_tab_widget(self.tabs)
        self.tabs.split_solicitado.connect(self._ao_split_solicitado)

        self.tabs.currentChanged.connect(

            lambda: self._barra_central.set_editor(self.tabs.get_current_editor())

        )
        self.tabs.currentChanged.connect(self._sincronizar_contexto_ia_arquivo)
        self.tabs.aba_adicionada.connect(self._conectar_editor_contexto_ia)
        for _editor_contexto in self.tabs.editores.values():
            self._conectar_editor_contexto_ia(_editor_contexto)

        # reexecuta a busca inline (Ctrl+F) no editor que ganhou foco ao trocar de aba

        self.tabs.currentChanged.connect(self._ao_trocar_aba_busca_inline)

        # ▼ NOVO — quando a aba ativa muda, revela o arquivo no FileTree

        self.tabs.currentChanged.connect(self._ao_revelar_aba_no_tree)

        self.tabs.currentChanged.connect(self._sync_arvore_com_aba)

        # O hot-reload difere o realce de abas inativas para evitar travamentos.
        # Aplica esse tema quando cada editor passa a ser a aba ativa.
        self.tabs.currentChanged.connect(self._aplicar_tema_pendente_aba)

        layout_central.addWidget(self._barra_central)
        self.tabs.currentChanged.connect(
            self._navegador_host.sincronizar_aba_ativa
        )

        # Split editor: self.tabs fica dentro de um QSplitter horizontal
        # para suportar painéis secundários via drag (IMP-15)
        self._splitter_editor = QSplitter(Qt.Horizontal)
        self._splitter_editor.setHandleWidth(4)
        self._splitter_editor.setChildrenCollapsible(False)
        self._splitter_editor.addWidget(self.tabs)
        self._paineis_secundarios: list = []   # TabWidget extras
        layout_central.addWidget(self._splitter_editor)

        self._card_editor = coluna_central

        splitter_col2.addWidget(coluna_central)
        if splitter_col2.count() > 0:
            splitter_col2.setCollapsible(0, False)

        # ── motor de busca ────────────────────────────────────────────

        classe_motor_busca = self._carregar_motor("BUSCAS")
        self._motor_busca = None
        self._painel_busca_global = None
        self._command_palette = None
        self._search_host = None
        if isinstance(classe_motor_busca, type):
            try:
                PainelBuscaGlobal = self._motor_loader.carregar_modulo(
                    "BUSCAS", "painel_busca_global"
                ).PainelBuscaGlobal
                CommandPalette = self._motor_loader.carregar_modulo(
                    "BUSCAS", "command_palette"
                ).CommandPalette
                self._search_host = LegacyMainWindowSearchHost(self)
                self._motor_busca = classe_motor_busca(self._search_host)
                self._painel_busca_global = PainelBuscaGlobal(
                    host=self._search_host
                )
                self._command_palette = CommandPalette(
                    self, host=self._search_host
                )
                self._registrar_motor_ativo("BUSCAS")
            except Exception as exc:
                self._search_host = None
                self._registrar_falha_inicializacao_motor("BUSCAS", exc)

        self._ultimo_termo_global = ""

        self._ultimo_filtro_arvore = ""

        # ── debounce para filtro * da árvore (evita freeze por keystroke) ──

        self._timer_filtro_arvore = QTimer(self)

        self._timer_filtro_arvore.setSingleShot(True)

        self._timer_filtro_arvore.timeout.connect(

            self._ao_filtrar_arvore_debounced

        )

        # ── painel resultados grep (@) ────────────────────────────────

        # A busca global só é instanciada quando o perfil habilita BUSCAS.

        if self._painel_busca_global is not None:
            self._painel_busca_global.abrir_resultado.connect(
                self._ao_abrir_resultado_grep
            )

        # ── command palette (>) ───────────────────────────────────────


        self._barra_central.instalar_atalhos(self)

        self._barra_central.buscar_global.connect(self._ao_buscar_global)

        self._barra_central.buscar_arquivo.connect(self._ao_buscar_arquivo)

        self._barra_central.ir_para_linha.connect(self._ao_ir_para_linha)

        self._barra_central.modo_substituicao.connect(self._ao_modo_substituicao)

        self._barra_central.fechar.connect(self._ao_fechar_busca_global)

        self._barra_central.proximo.connect(self._ao_confirmar_busca_global)

        self._barra_central.setEnabled(
            self._motor_busca is not None
            or self._motor_loader.motor_ativo("NAVEGADOR")
        )
        self.terminal_tabs = TerminalTabWidget(
            motor_loader=self._motor_loader,
            terminal_host=self._terminal_host,
            environment_host=self._environment_host,
            shared_venv_host=self._shared_venv_host,
        )

        self.terminal_tabs.navegar_para_erro.connect(self._ao_navegar_erro_terminal)
        self.terminal_tabs.abrir_arquivo_solicitado.connect(self.abrir_arquivo)
        self.terminal_tabs.contexto_terminal_solicitado.connect(
            self._anexar_saida_terminal_chat
        )

        self.terminal_tabs.executar_solicitado.connect(self.executar_codigo)

        self.terminal_tabs.debug_solicitado.connect(self._iniciar_debug)

        self.terminal_tabs.aba_vai_fechar.connect(self._ao_fechar_aba_terminal)

        splitter_col2.addWidget(self.terminal_tabs)
        if splitter_col2.count() > 1:
            splitter_col2.setCollapsible(1, False)
        if self.terminal_tabs.terminal_disponivel:
            self.terminal_tabs.hide()  # terminais reais aparecem ao abrir projeto
        else:
            self.terminal_tabs.show()  # o placeholder explica o estado do motor

        splitter_col2.setSizes(
            tamanhos_splitter_para_janela(
                self,
                splitter_col2,
                SPLITTER_COL2,
                (0.74, 0.26),
                horizontal=False,
            )
        )

        _cor_cen2 = _tg().cor("interface.fundo_painel_central", "#0A1210")

        card_central = PainelCard(_cor_cen2)
        card_central.setMinimumWidth(400)

        card_central._layout.addWidget(splitter_col2)

        splitter_principal.addWidget(card_central)

        card_ia = PainelCard(_cor_cen2)
        card_ia.setMinimumWidth(120)
        card_ia._layout.addWidget(self.painel_ia)
        splitter_principal.addWidget(card_ia)
        self._card_ia = card_ia
        card_ia.setVisible(self._painel_ia_habilitado)

        self.tabs.currentChanged.connect(self._ao_trocar_aba_editor_json)

        self.tabs.currentChanged.connect(self._ao_trocar_aba_imagem)

        self.tabs.currentChanged.connect(self._ao_trocar_aba_breakpoint)

        self.tabs.aba_fechada.connect(self._ao_fechar_aba_editor)

        splitter_principal.setSizes(
            tamanhos_splitter_para_janela(
                self,
                splitter_principal,
                SPLITTER_PRINCIPAL,
                (0.18, 0.62, 0.20),
                horizontal=True,
            )
        )

        # Injeta splitters na barra de título agora que todos existem

        self._barra_aba_topo.injetar_splitters(

            {

                "principal": self._splitter_principal,

                "col1": self._splitter_col1,

                "col2": self._splitter_col2,

            }

        )

        self.statusBar().showMessage("Pronto")

        # ── widgets permanentes da statusbar (direita → esquerda) ─────

        from CONFIGURA_ import PASTA_APPDATA
        self._python_picker_habilitado = self._motor_loader.motor_ativo(
            "AMBIENTE_python"
        )
        self._python_picker_carregado = False
        self._python_picker_disponivel = False
        self._python_picker = self._criar_placeholder_painel(
            "Ambiente Python",
            "Carregará após a janela ficar pronta."
            if self._python_picker_habilitado
            else "Motor desativado no perfil ativo.",
        )

        self._lbl_projeto_info = QLabel("informa ")

        self._lbl_projeto_info.setStyleSheet(

            f"color: {tema_global().cor('interface.texto_fraco', '#6b8f6b')};"

            f" font-size: 11px; padding: 0 8px;"

        )

        self._btn_traducao = QPushButton()
        self._btn_traducao.setFixedSize(52, 22)
        self._btn_traducao.setCursor(Qt.PointingHandCursor)
        self._btn_traducao.setStyleSheet(
            "QPushButton {"
            f" color: {tema_global().cor('interface.texto_destaque', '#4ec994')};"
            " background: transparent; border: 1px solid "
            f"{tema_global().cor('interface.texto_fraco', '#6b8f6b')};"
            " border-radius: 3px; padding: 0 5px; font-weight: 600;"
            "}"
            "QPushButton:hover { background: rgba(80, 150, 100, 35); }"
        )
        self._btn_traducao.clicked.connect(self._alternar_traducao)
        self._config.registrar_ouvinte_traducao(self._atualizar_botao_traducao)
        self._atualizar_botao_traducao(self._config.traducao_ativa())

        btn_appdata = QPushButton()

        btn_appdata.setIcon(icone_tema("mdi.folder-cog-outline"))

        btn_appdata.setIconSize(QSize(16, 16))

        btn_appdata.setToolTip(f"Abrir pasta de configuracao\n{PASTA_APPDATA}")

        btn_appdata.setFixedSize(22, 22)

        btn_appdata.setCursor(Qt.PointingHandCursor)

        btn_appdata.setStyleSheet(

            "QPushButton { background: transparent; border: none; padding: 0; }"

            "QPushButton:hover { background: #1a2a1a; border-radius: 3px; }"

        )

        btn_appdata.clicked.connect(self._abrir_pasta_appdata)

        # ordem: projeto_info | tradução | python_picker | btn_appdata

        self.statusBar().addPermanentWidget(self._lbl_projeto_info)

        self.statusBar().addPermanentWidget(self._btn_traducao)

        self.statusBar().addPermanentWidget(self._python_picker)

        self.statusBar().addPermanentWidget(btn_appdata)

        # log_print → status bar (output do usuário aparece aqui também)

        try:
            from LOG_.log_print import log_print
            log_print.status_msg.connect(

                lambda msg, ms: self.statusBar().showMessage(msg, ms)

            )

        except Exception:
            pass

        self.tabs.currentChanged.connect(self._ao_trocar_aba_cursor)

    def _atualizar_botao_traducao(self, ativo: bool | None = None) -> None:
        botao = getattr(self, "_btn_traducao", None)
        if botao is None:
            return
        ativo = self._config.traducao_ativa() if ativo is None else ativo
        botao.setText("PT-BR" if ativo else "EN")
        botao.setToolTip(
            "Tradução PT-BR ativada. Clique para mostrar as mensagens originais."
            if ativo
            else "Mensagens originais em inglês. Clique para ativar a tradução PT-BR."
        )

    def _alternar_traducao(self) -> None:
        try:
            novo_estado = not self._config.traducao_ativa()
            self._config.definir_traducao_ativa(novo_estado)
            self.statusBar().showMessage(
                "Tradução PT-BR ativada."
                if novo_estado
                else "Tradução desativada; mensagens originais serão exibidas.",
                3500,
            )
        except Exception as erro:
            self.statusBar().showMessage(
                f"Não foi possível salvar a preferência de tradução: {erro}",
                6000,
            )

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter, QColor
        painter = QPainter(self)

        cor = tema_global().cor("interface.contorno_ui", "transparent")
        qc  = QColor(cor)
        if qc.isValid() and qc.alpha() > 0:
            painter.fillRect(self.rect(), qc)

        painter.end()

    # ── Sincronização de estado da janela ───────────────────────────────────

    def changeEvent(self, event):
        """Sincroniza botão maximizar quando o Windows muda o estado da janela
        (snap, Win+↑, duplo-clique no título nativo, etc.)."""
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.WindowStateChange:
            _max = self.isMaximized()
            bld  = getattr(self, '_barra_lateral_direita', None)
            if bld is not None:
                bld.sincronizar_estado_max(_max)
            bat  = getattr(self, '_barra_aba_topo', None)
            if bat is not None:
                bat._maximizado = _max
        super().changeEvent(event)

    def nativeEvent(self, event_type, message):
        """WM_NCHITTEST: bordas de resize + HTCAPTION para Windows Snap via drag."""
        import sys
        if sys.platform != 'win32':
            return super().nativeEvent(event_type, message)

        import ctypes
        import ctypes.wintypes as _wt
        WM_NCHITTEST = 0x0084
        msg = ctypes.cast(int(message), ctypes.POINTER(_wt.MSG)).contents
        if msg.message == WM_NCHITTEST:
            from PySide6.QtCore import QPoint
            from PySide6.QtWidgets import QApplication
            x = ctypes.c_int16(msg.lParam & 0xFFFF).value
            y = ctypes.c_int16((msg.lParam >> 16) & 0xFFFF).value
            pos = self.mapFromGlobal(QPoint(x, y))
            pw, ph = self.width(), self.height()
            brd = 6   # px da borda de resize
            maximizado = self.isMaximized()

            # Bordas de resize (só quando não maximizado)
            if not maximizado:
                esq    = pos.x() < brd
                dir_   = pos.x() > pw - brd
                topo   = pos.y() < brd
                baixo  = pos.y() > ph - brd
                if topo  and esq:   return True, 13  # HTTOPLEFT
                if topo  and dir_:  return True, 14  # HTTOPRIGHT
                if baixo and esq:   return True, 16  # HTBOTTOMLEFT
                if baixo and dir_:  return True, 17  # HTBOTTOMRIGHT
                if topo:            return True, 12  # HTTOP
                if baixo:           return True, 15  # HTBOTTOM
                if esq:             return True, 10  # HTLEFT
                if dir_:            return True, 11  # HTRIGHT

            # HTCAPTION na barra de título → Windows Snap ao arrastar
            barra   = getattr(self, '_barra_aba_topo', None)
            barra_h = barra.height() if barra else 28
            bld_w   = 30   # largura fixa da BarraLateralDireita
            if pos.y() < barra_h and pos.x() < pw - bld_w:
                widget_sob = QApplication.widgetAt(QPoint(x, y))
                def _widget_interativo(w):
                    """Retorna True se w ou qualquer ancestral é interativo (botão, input, aba)."""
                    from PySide6.QtWidgets import QAbstractButton, QLineEdit
                    try:
                        from _NUCLEO_.APP.barra_aba_topo import AbaWidget, MaisAbasWidget
                    except Exception:
                        AbaWidget = type(None)
                        MaisAbasWidget = type(None)
                    tipos = (QAbstractButton, QLineEdit, AbaWidget, MaisAbasWidget)
                    while w is not None:
                        if isinstance(w, tipos):
                            return True

                        w = w.parent()

                    return False

                if not _widget_interativo(widget_sob):
                    return True, 2   # HTCAPTION

            return True, 1   # HTCLIENT

        return super().nativeEvent(event_type, message)

    # ⚠️  except genérico vazio

    def _encerrar_workers_motores(self) -> list[str]:
        """Encerra os workers declarados pelos widgets e drena as QThreads
        conhecidas antes de a janela e o QApplication serem destruídos.

        Alguns motores mantêm threads sem parent Qt e, por isso, elas não
        aparecem em findChildren(QThread). Primeiro chamamos o contrato de
        encerramento dos widgets; em seguida também verificamos threads
        parentadas e referências diretas/coleções guardadas pelos widgets.
        """
        from COMPARTILHADO_.THREAD.ciclo_vida import (
            encerrar_thread,
            executar_shutdown,
        )

        raizes = [self]
        raizes.extend(
            janela for janela in tuple(getattr(self, "_janelas_flutuantes", ()))
            if isinstance(janela, QWidget)
        )

        widgets = []
        threads = []
        vistos_widgets = set()
        vistos_threads = set()
        vistos_containers = set()

        def adicionar_thread(thread):
            if isinstance(thread, QThread) and id(thread) not in vistos_threads:
                vistos_threads.add(id(thread))
                threads.append(thread)

        def coletar_threads(valor):
            if isinstance(valor, QThread):
                adicionar_thread(valor)
            elif isinstance(valor, dict):
                if id(valor) in vistos_containers:
                    return
                vistos_containers.add(id(valor))
                for item in valor.values():
                    coletar_threads(item)
            elif isinstance(valor, (list, tuple, set)):
                if id(valor) in vistos_containers:
                    return
                vistos_containers.add(id(valor))
                for item in valor:
                    coletar_threads(item)

        for raiz in raizes:
            try:
                widgets_raiz = (raiz, *raiz.findChildren(QWidget))
                threads_raiz = raiz.findChildren(QThread)
            except RuntimeError:
                # Janelas flutuantes fechadas podem manter wrappers Python
                # depois que o objeto C++ do Qt já foi destruído.
                continue
            for widget in widgets_raiz:
                if id(widget) not in vistos_widgets:
                    vistos_widgets.add(id(widget))
                    widgets.append(widget)
            for thread in threads_raiz:
                adicionar_thread(thread)

        for widget in widgets:
            try:
                for valor in vars(widget).values():
                    coletar_threads(valor)
            except (TypeError, RuntimeError):
                pass

        # Os próprios motores conhecem cancelamento e referências a workers
        # sem parent Qt; use esse contrato antes do fallback genérico.
        for widget in widgets:
            try:
                encerrar = getattr(widget, "encerrar_threads_bg", None)
            except RuntimeError:
                continue
            if callable(encerrar):
                executar_shutdown(
                    f"{type(widget).__name__}.encerrar_threads_bg",
                    encerrar,
                )

        ainda_ativas = []
        for thread in threads:
            try:
                if not thread.isRunning():
                    continue
                if getattr(thread, "_hen_cooperative_shutdown", False):
                    ainda_ativas.append(
                        getattr(thread, "objectName", lambda: "")()
                        or type(thread).__name__
                    )
                    continue
                parar = getattr(thread, "parar", None)
                if callable(parar):
                    executar_shutdown(
                        f"{type(thread).__name__}.parar",
                        parar,
                    )
                if not thread.isRunning():
                    continue
                thread.requestInterruption()
                if not encerrar_thread(thread, timeout_ms=3000):
                    ainda_ativas.append(
                        getattr(thread, "objectName", lambda: "")()
                        or type(thread).__name__
                    )
            except RuntimeError:
                # O Qt pode já ter destruído uma thread que terminou.
                continue
            except Exception as exc:
                ainda_ativas.append(type(thread).__name__)
                try:
                    from LOG_.log import log
                    log.erro(
                        "base.py",
                        "_encerrar_workers_motores",
                        f"falha ao encerrar thread: {exc}",
                    )
                except Exception:
                    pass
        try:
            from PySide6.QtCore import QThreadPool
            if not QThreadPool.globalInstance().waitForDone(3000):
                ainda_ativas.append("QThreadPool")
        except Exception as exc:
            ainda_ativas.append("QThreadPool")
            try:
                from LOG_.log import log
                log.erro(
                    "base.py",
                    "_encerrar_workers_motores",
                    f"falha ao aguardar QThreadPool: {exc}",
                )
            except Exception:
                pass
        return ainda_ativas

    def closeEvent(self, event):
        try:
            from LOG_.log import log
            log.info("base.py", "closeEvent", "\n")
            log.info("base.py", "closeEvent", "═" * 70)
            log.info(
                "base.py",
                "closeEvent",
                f">>> FECHAMENTO DA MAINWINDOW: projeto={self.current_project_path} <<<",
            )
            log.info("base.py", "closeEvent", "═" * 70)
            log.info("base.py", "closeEvent", "\n")
        except Exception:
            pass
        try:
            from LOG_.log import log
            log.info(
                "base.py",
                "closeEvent",
                f"MainWindow fechando: projeto={self.current_project_path}",
            )
        except Exception:
            pass
        if self._fechando_ide:
            event.accept()
            return

        self._fechando_ide = True
        _fg_close = None
        _threads_impedindo_fechamento = []
        _picker_dialog = getattr(self, "_picker_dialog", None)
        try:
            _thread_busca_picker = getattr(
                _picker_dialog, "_thread_buscador", None
            )
        except RuntimeError:
            _thread_busca_picker = None

        try:
            # ── Overlay de fechamento ─────────────────────────────────────────────
            # O guard é aberto manualmente aqui, portanto precisa ser fechado
            # explicitamente no finally. Sem __exit__(), o overlay fica preso
            # na janela e o processo não conclui visualmente o shutdown.
            try:
                from COMPARTILHADO_.UTILITARIOS.freeze_guard import FreezeGuard as _FG
                _fg_close = _FG(self, "Fechando hen IDE…")
                _fg_close.__enter__()
            except Exception:
                _fg_close = None

            from COMPARTILHADO_.THREAD.ciclo_vida import executar_shutdown

            # A ordem é centralizada: cada etapa falha isoladamente para que um
            # editor problemático não impeça os demais recursos de encerrarem.
            executar_shutdown(
                "atualizador.timer.stop",
                lambda: self._timer_atualizacao.stop()
                if getattr(self, "_timer_atualizacao", None) else None,
            )
            executar_shutdown(
                "picker_dialog.close",
                lambda: _picker_dialog.close()
                if _picker_dialog is not None else None,
            )
            executar_shutdown(
                "terminal_tabs.encerrar_todos_processos",
                self.terminal_tabs.encerrar_todos_processos,
            )
            executar_shutdown(
                "navegador.encerrar",
                self._navegador_host.encerrar,
            )

            def _parar_indexador():
                indexador = getattr(self, "_indexador", None)
                if indexador is not None and not indexador.parar():
                    _threads_impedindo_fechamento.append("ThreadIndexacao")

            executar_shutdown(
                "indexador.parar",
                _parar_indexador,
            )
            executar_shutdown(
                "motor_busca.cancelar_grep",
                lambda: self._motor_busca.cancelar_grep()
                if getattr(self, "_motor_busca", None)
                and hasattr(self._motor_busca, "cancelar_grep")
                else None,
            )
            executar_shutdown(
                "inteligencia.encerrar",
                lambda: self._intelligence_host.encerrar(),
            )
            _threads_impedindo_fechamento.extend(
                self._encerrar_workers_motores()
            )
            if _thread_busca_picker is not None:
                try:
                    if _thread_busca_picker.isRunning():
                        _threads_impedindo_fechamento.append(
                            "PythonInterpreterSearch"
                        )
                except RuntimeError:
                    pass
            if _threads_impedindo_fechamento:
                mensagem = (
                    "A janela permanecerá aberta porque algumas tarefas "
                    "ainda não encerraram: "
                    + ", ".join(_threads_impedindo_fechamento)
                )
                try:
                    self.statusBar().showMessage(mensagem, 10000)
                    from LOG_.log import log
                    log.erro("base.py", "closeEvent", mensagem)
                except Exception:
                    pass
                return

            try:
                from COMPARTILHADO_.APPDATA.backup import fazer_backup
                fazer_backup()
            except Exception:
                pass

            if hasattr(self, "_gerenciador_abas"):
                try:
                    self._gerenciador_abas.salvar_sessao(
                        self.current_project_path or ""
                    )
                except Exception:
                    pass

            try:
                self._salvar_layout_paineis()  # IMP-09
            except Exception:
                pass

            # O picker em modo dialog pertence a este mesmo processo. Não
            # deixá-lo manter o QApplication vivo depois que o editor fechou.
            picker = getattr(self, "_picker_dialog", None)
            if picker is not None:
                try:
                    if picker.isVisible():
                        try:
                            from LOG_.log import log
                            log.info(
                                "base.py",
                                "closeEvent",
                                "fechando JanelaPicker dialog junto com MainWindow",
                            )
                        except Exception:
                            pass
                        picker.close()
                except RuntimeError:
                    # WA_DeleteOnClose já pode ter destruído o C++ object,
                    # mantendo apenas o wrapper Python em _picker_dialog.
                    try:
                        from LOG_.log import log
                        log.erro(
                            "base.py",
                            "closeEvent",
                            "JanelaPicker dialog já estava destruída ao fechar MainWindow",
                        )
                    except Exception:
                        pass
                    self._picker_dialog = None

            for nome_motor in tuple(self._motores_instanciados):
                try:
                    self._motor_loader.marcar_encerrado(nome_motor)
                except Exception:
                    pass
            app = QApplication.instance()
            restantes = desregistrar_janela(app, self)
            self._hen_finalizar_aplicacao = not restantes
            janela_ativa = restantes[-1] if restantes else None
            for gerenciador in (self._config, self._tema):
                try:
                    if getattr(gerenciador, "_janela", None) is self:
                        gerenciador._janela = janela_ativa
                except RuntimeError:
                    pass
            event.accept()
        finally:
            if _fg_close is not None:
                try:
                    _fg_close.fechar_agora()
                except Exception:
                    pass

            if _threads_impedindo_fechamento:
                self._fechando_ide = False
                super().closeEvent(event)
                event.ignore()
                return

            try:
                from LOG_.log import log
                log.info("base.py", "closeEvent", "shutdown concluído — encerrando QApplication")
            except Exception:
                pass

            super().closeEvent(event)
            app = QApplication.instance()
            if app is not None and self._hen_finalizar_aplicacao:
                QTimer.singleShot(
                    0,
                    lambda app=app: app.quit()
                    if not janelas_ativas(app) else None,
                )

    # ── Picker dialog ─────────────────────────────────────────────────────────

    def _abrir_picker_dialog(self):
        """Abre o JanelaPicker em modo não-modal — permite selecionar/clonar
        projetos sem fechar a janela de editor atual."""
        picker_atual = getattr(self, "_picker_dialog", None)
        if picker_atual is not None:
            try:
                if picker_atual.isVisible():
                    picker_atual.raise_()
                    picker_atual.activateWindow()
                    return
            except RuntimeError:
                # A janela foi fechada com WA_DeleteOnClose. A referência
                # Python pode sobreviver ao C++ object destruído.
                self._picker_dialog = None

        from _NUCLEO_.APP.Boas_Vindas.janela_picker import JanelaPicker
        picker = JanelaPicker(
            modo="dialog",
            parent=None,
            motor_loader=self._motor_loader,
        )
        self._picker_dialog = picker
        picker.conta_github_alterada.connect(self._ao_conta_github_alterada)
        try:
            from LOG_.log import log
            log.info("base.py", "_abrir_picker_dialog", "JanelaPicker criada: modo=dialog")
        except Exception:
            pass
        picker.destroyed.connect(
            lambda _obj=None, p=picker: (
                setattr(self, "_picker_dialog", None)
                if getattr(self, "_picker_dialog", None) is p else None
            )
        )
        from ..window_geometry import exibir_janela_adaptativa
        exibir_janela_adaptativa(picker)
        try:
            from LOG_.log import log
            log.info("base.py", "_abrir_picker_dialog", "JanelaPicker.show() chamado: modo=dialog")
        except Exception:
            pass

    def _ao_conta_github_alterada(self):
        """Propaga a conta ativa do Launcher para os painéis da IDE."""
        from _MOTORES_.GITS.git_config import config_github

        config_github().carregar()
        painel_git = getattr(self.painel_git, "git", None)
        atualizar = getattr(painel_git, "atualizar_conta", None)
        if callable(atualizar):
            atualizar()
