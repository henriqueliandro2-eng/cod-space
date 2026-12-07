# _NUCLEO_.APP/main_window/mixin_projeto.py


"""MixinProjeto — abrir/criar projeto, venv e salvar/abrir arquivo.

Parte do pacote main_window/ — ver main_window/__init__.py.
Gerado a partir da divisão de main_window.py (arquivo único de 4607 linhas).
"""


import atexit
import os
import time
from collections.abc import Callable
from _NUCLEO_.contratos import CapabilityUnavailable
import shutil
import subprocess
import sys
import tempfile
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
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
from PySide6.QtGui import QTextCursor, QPainter, QColor, QBrush, QPainterPath, QRegion, QAction, QKeySequence, QPen
from PySide6.QtCore import QEvent, QRectF
from PySide6.QtCore import Qt, QTimer, QSize, QThread, Signal, QSettings
from ..tab_widget import TabWidget
from ..terminal_tab_widget import TerminalTabWidget

from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.gerenciador_configurar import config_global
from _NUCLEO_.APP.GerenciadorAbas_AutoSalve import GerenciadorAbas_AutoSalve
from _NUCLEO_.contratos import MotorIndisponivel
from CONFIGURA_ import (
    TITULO_APP,

    GEOMETRIA_APP,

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

    ATALHO_NOVO_PROJETO,

    ATALHO_ABRIR_PROJETO,

    ATALHO_ABRIR_ARQUIVO,

    ATALHO_SALVAR,

    ATALHO_EXECUTAR,

    ATALHO_TAREFAS_PROJETO,

    ATALHO_TAREFAS_GLOBAIS,

    ATALHO_EDITAR_TEMA,

    ATALHO_EDITAR_ATALHOS,

    ATALHO_EDITOR_CONFIG,

    ATALHO_AUTOCOMPLETE,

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



from .workers import _AnalisadorProjeto, _garantir_hen_no_gitignore, _threads_vivas_analisador


def _qobject_valido(objeto) -> bool:
    if objeto is None:
        return False
    try:
        import shiboken6
    except ImportError:
        return True
    try:
        return bool(shiboken6.isValid(objeto))
    except (RuntimeError, TypeError):
        return False


class MixinProjeto:
    """abrir/criar projeto, venv e salvar/abrir arquivo.

    Mixin combinado em MainWindow — depende dos atributos criados por
    MainWindowBase.__init__/_montar_ui (self.tabs, self.painel_arquivos, etc.)."""

    def _abrir_pasta_appdata(self):
        from CONFIGURA_ import PASTA_APPDATA
        from PySide6.QtWidgets import QFileDialog
        caminho, _ = QFileDialog.getOpenFileName(
            self,
            "Pasta de dados hen — abrir arquivo",
            PASTA_APPDATA,
        )
        if caminho:
            self.abrir_arquivo(caminho)

    # ══════════════════════════════════════════════════════════════════

    # Navegação pelo outline (busca global)

    # ══════════════════════════════════════════════════════════════════

    # ⚠️  except genérico vazio

    def abrir_projeto(self, caminho: str = None):
        # ── Guard: impede duplo clique / re-entrada durante carregamento ─────────
        if getattr(self, "_abrindo_projeto", False):
            from LOG_.log import log
            log.aviso("mixin_projeto.py", "abrir_projeto",
                      "chamada ignorada — já existe um projeto sendo aberto")
            return

        if not caminho:
            _s = QSettings("hen", "hen_IDE")

            _pasta_ini = _s.value("ultima_pasta_abrir_projeto", PASTA_PROJETOS)

            caminho = QFileDialog.getExistingDirectory(

                self, "Abrir Projeto", _pasta_ini

            )

            if caminho:
                _s.setValue("ultima_pasta_abrir_projeto", caminho)

        if not caminho:
            self._fechar_loading_overlay()
            return

        if not os.path.isdir(caminho):
            overlay = getattr(self, "_loading_overlay", None)
            self._loading_overlay = None
            if overlay is not None:
                overlay.fechar()
            QMessageBox.warning(

                self, "Projeto não encontrado", f"A pasta não existe mais:\n{caminho}"

            )

            return

        # ── Ativa loading ─────────────────────────────────────────────────────────
        from LOG_.log import log
        from COMPARTILHADO_.UTILITARIOS.freeze_guard import FreezeGuard
        self._abrindo_projeto = True
        self._restauracao_sessao_pendente = False
        self._fechamento_loading_pendente = False
        nome_proj = os.path.basename(caminho)
        self.statusBar().showMessage(f"Abrindo {nome_proj}…")
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QEventLoop, Qt
        QApplication.setOverrideCursor(Qt.WaitCursor)
        overlay = getattr(self, "_loading_overlay", None)

        try:
            if overlay is not None and not getattr(overlay, "_fechado", False):
                overlay.set_mensagem(f"Abrindo workspace {nome_proj}...")
                QApplication.processEvents(
                    QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
                )
                self._abrir_projeto_interno(
                    caminho,
                    ao_progredir=getattr(self, "_ao_progredir", None),
                )
            else:
                # O atraso também cobre os callbacks deferred (Git, BUSCAS e IA).
                with FreezeGuard(
                    self,
                    f"Abrindo {nome_proj}…",
                    fechar_apos_ms=1200,
                ):
                    self._abrir_projeto_interno(
                        caminho,
                        ao_progredir=getattr(self, "_ao_progredir", None),
                    )
        finally:
            self._abrindo_projeto = False
            QApplication.restoreOverrideCursor()
            if overlay is not None:
                if self._restauracao_sessao_pendente:
                    self._fechamento_loading_pendente = True
                else:
                    self._agendar_fechamento_loading_overlay(1200)

    def _atualizar_mensagem_loading(
        self,
        mensagem: str,
        ao_progredir: Callable[[str], None] | None = None,
    ) -> None:
        callback = ao_progredir or getattr(self, "_reportar_progresso", None)
        if callable(callback):
            callback(mensagem)
            return
        overlay = getattr(self, "_loading_overlay", None)
        if overlay is None or getattr(overlay, "_fechado", False):
            return
        overlay.set_mensagem(mensagem)
        overlay.repaint()
        from PySide6.QtCore import QEventLoop, QThread
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            app.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )

    def _ao_concluir_restauracao_sessao(self) -> None:
        self._restauracao_sessao_pendente = False
        self._atualizar_mensagem_loading("Finalizando ambiente do editor...")
        if self._fechamento_loading_pendente:
            self._fechamento_loading_pendente = False
            self._agendar_fechamento_loading_overlay(250)

    def _ao_primeira_aba_restaurada(self) -> None:
        """Libera a janela após a aba ativa; as demais seguem em segundo plano."""
        self._restauracao_sessao_pendente = False
        self._atualizar_mensagem_loading(
            "Arquivo ativo pronto; carregando outras abas..."
        )
        if self._fechamento_loading_pendente:
            self._fechamento_loading_pendente = False
            self._agendar_fechamento_loading_overlay(250)

    def _agendar_fechamento_loading_overlay(self, atraso_ms: int = 900) -> None:
        if getattr(self, "_loading_overlay_finalizacao_agendada", False):
            return
        self._loading_overlay_finalizacao_agendada = True
        QTimer.singleShot(max(0, int(atraso_ms)), self._fechar_loading_overlay)

    def _fechar_loading_overlay(self) -> None:
        self._loading_overlay_finalizacao_agendada = False
        overlay = getattr(self, "_loading_overlay", None)
        self._loading_overlay = None
        if overlay is not None:
            overlay.fechar_suave()

    def _abrir_projeto_interno(
        self,
        caminho: str,
        ao_progredir: Callable[[str], None] | None = None,
    ):
        """Corpo real de abrir_projeto() — separado para que o guard/loading
        fique limpo e o finally sempre restaure o cursor."""
        inicio_abertura = time.perf_counter()
        progresso = ao_progredir or getattr(self, "_reportar_progresso", None)

        def _progredir(mensagem: str) -> None:
            self._atualizar_mensagem_loading(mensagem, progresso)

        from LOG_.log import log
        log.info("mixin_projeto.py", "_abrir_projeto_interno",
                 f"abrindo projeto: {caminho}")

        self._barra_aba_topo.registrar_projeto_aberto(caminho)

        _projeto_anterior = self.current_project_path  # IMP-02: captura antes de atualizar
        self.current_project_path = caminho

        # terminal: aparece somente ao abrir projeto, quando o motor existe.
        terminal_disponivel = self.terminal_tabs.terminal_disponivel
        if terminal_disponivel:
            if not self.terminal_tabs.isVisible():
                self.terminal_tabs.show()
            if self.terminal_tabs.count() == 0:
                self.terminal_tabs.add_new_terminal(
                    "powershell", project_path=caminho
                )
            elif _projeto_anterior:
                # A troca de projeto limpa somente o texto visível. Os shells
                # continuam vivos; nenhum processo do terminal é encerrado.
                self.terminal_tabs.limpar_saidas()

        _garantir_hen_no_gitignore(caminho)

        self.tabs.project_path = caminho

        # Invalida cache de I/O do quick-fix ao trocar de projeto
        if getattr(self.tabs, "editor_disponivel", False):
            try:
                modulo_quick_fix = self._motor_loader.carregar_modulo(
                    "EDITORES", "Autocomplete.quick_fix"
                )
                modulo_quick_fix.modulo_em_venv.cache_clear()
            except MotorIndisponivel:
                pass

        # Helper local: dá ciclos ao event loop para o spinner animar.
        # IMPORTANTE: registrar os QTimer.singleShot APENAS no fim da função,
        # depois de todos os _pev() — se registrados antes, o processEvents()
        # os dispara imediatamente, tornando-os síncronos e bloqueando a UI.
        from PySide6.QtCore import QEventLoop

        def _pev():
            QApplication.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )

        # Primeiro frame: árvore de arquivos — o usuário precisa ver imediatamente
        _progredir("Abrindo arquivos do projeto...")
        self.painel_arquivos.set_projeto(caminho)
        _pev()

        _progredir("Carregando tarefas e índice do projeto...")
        if hasattr(self, "_tarefas"):
            self._tarefas.carregar_projeto(caminho)
        _pev()

        if self._indexador:
            self._indexador.parar()
            # Espera o thread terminar antes de soltar a referência;
            # sem isso o GC destrói o QThread ainda em execução.
            if hasattr(self._indexador, 'wait') and self._indexador.isRunning():
                self._indexador.quit()
                self._indexador.wait(2000)
        _pev()

        self._indexador = None
        if getattr(self.tabs, "editor_disponivel", False):
            try:
                Indexador = self._motor_loader.carregar_modulo(
                    "EDITORES", "Indexador"
                ).Indexador
                self._indexador = Indexador(caminho)
                self._indexador.iniciar(
                    callback_concluido=self._ao_indexar_concluido
                )
            except MotorIndisponivel as exc:
                self._avisos_motores.append(str(exc))

        for editor in self.tabs.editores.values():
            editor.set_projeto(caminho)
        _pev()

        if terminal_disponivel:
            for i in range(self.terminal_tabs.count()):
                t = self.terminal_tabs.terminais.get(i)
                if t and hasattr(t, "set_project_path"):
                    t.set_project_path(caminho)

            # Atualiza aba Pacotes se estiver aberta.
            self.terminal_tabs.set_project_path_pacotes(caminho)

        # Atualiza python picker para mostrar a venv do novo projeto
        if hasattr(self, "_python_picker"):
            atualizar_projeto = getattr(self._python_picker, "set_projeto", None)
            if callable(atualizar_projeto):
                atualizar_projeto(caminho)
        _pev()

        # IMP-01/02: salva sessão do projeto ANTERIOR antes de limpar as abas
        if hasattr(self, '_gerenciador_abas') and _projeto_anterior:
            try:
                self._gerenciador_abas.salvar_sessao(_projeto_anterior)
            except Exception:
                pass
        _pev()

        self.tabs.clear()
        _pev()

        # Bug #8: fecha abas de explorer do projeto ANTERIOR no painel de
        # terminais (TarefasExplorer, ExecutavelExplorer, JsonExplorer).
        # Essas abas são vinculadas ao projeto e ficavam "presas" ao trocar.
        # Abas de terminal real (PowerShell/Bash) são mantidas e têm o
        # diretório de trabalho atualizado via set_project_path() acima.
        if _projeto_anterior and terminal_disponivel:
            try:
                _TE = self._motor_loader.carregar_modulo(
                    "TERMINAIS", "Tarefas.tarefas_explorer"
                ).TarefasExplorer
                _EE = self._motor_loader.carregar_modulo(
                    "EXECUTAVEL", "executavel_explorer"
                ).ExecutavelExplorer
                _JE = self._motor_loader.carregar_modulo(
                    "TERMINAIS", "json_explorer"
                ).JsonExplorer
                _proj_norm = os.path.normcase(os.path.abspath(_projeto_anterior))
                _indices_fechar = []
                for _i in range(self.terminal_tabs.count()):
                    _w = self.terminal_tabs.widget(_i)
                    if isinstance(_w, (_TE, _EE, _JE)):
                        # Fecha apenas abas do projeto anterior (não abas globais)
                        _cam = os.path.normcase(os.path.abspath(
                            getattr(_w, "_caminho", "") or ""
                        ))
                        if _cam.startswith(_proj_norm + os.sep) or _cam == _proj_norm:
                            _indices_fechar.append(_i)
                for _i in sorted(_indices_fechar, reverse=True):
                    self.terminal_tabs.removeTab(_i)
            except Exception:
                pass
        _pev()

        # IMP-08: se este projeto tem sessão salva (abas/cursor de quando foi
        # fechado), restaura exatamente do jeito que o usuário deixou — em vez
        # de abrir sempre main.py/primeiro .py. Isso só acontece quando o
        # usuário escolhe abrir o projeto (Recentes/Abrir Projeto), nunca
        # automaticamente ao iniciar a IDE.
        _sessao_restaurada = False
        _progredir("Restaurando o workspace...")
        if (hasattr(self, '_gerenciador_abas')
                and getattr(self.tabs, "editor_disponivel", False)):
            try:
                self._restauracao_sessao_pendente = True
                ok, _ = self._gerenciador_abas.restaurar_sessao(
                    projeto_esperado=caminho,
                    ao_progredir=progresso,
                    ao_aba_inicial=self._ao_primeira_aba_restaurada,
                    ao_concluir=self._ao_concluir_restauracao_sessao,
                )  # IMP-02
                _sessao_restaurada = bool(ok)
                if not _sessao_restaurada:
                    self._restauracao_sessao_pendente = False
            except Exception:
                self._restauracao_sessao_pendente = False
                pass
        else:
            self._restauracao_sessao_pendente = False
        _pev()

        # Sem abas restauradas, revela o workspace padrão e abre um arquivo
        # de entrada conhecido quando o projeto tiver um.
        if not _sessao_restaurada or self.tabs.count() == 0:
            _progredir("Finalizando ambiente do editor...")
            self._garantir_paineis_workspace_visiveis()
            if not _sessao_restaurada and self.tabs.count() == 0:
                for relativo in (
                    "main.py",
                    "app.py",
                    "src/main.py",
                    "src/app.py",
                    "index.py",
                ):
                    arquivo_inicial = os.path.join(caminho, relativo)
                    if os.path.isfile(arquivo_inicial):
                        self.abrir_arquivo(arquivo_inicial)
                        break

        # ── Callbacks deferred — registrados AQUI, depois de todos os _pev() ──
        # Registrar antes causaria execução síncrona via processEvents() acima,
        # bloqueando a UI por minutos (motor_busca varre o projeto inteiro).
        QTimer.singleShot(0, lambda: self.painel_git.set_projeto(caminho))
        if self._motor_busca is not None:
            QTimer.singleShot(0, lambda: self._motor_busca.set_projeto())

        QTimer.singleShot(
            10, lambda: self._intelligence_host.set_project(caminho)
        )
        QTimer.singleShot(15, self._sincronizar_contexto_ia_arquivo)

        if terminal_disponivel:
            try:
                terminais = self.terminal_tabs
                indices = list(range(terminais.count()))
                indice_atual = terminais.currentIndex()
                if indice_atual in indices:
                    indices.remove(indice_atual)
                    indices.insert(0, indice_atual)

                terminal_atual = None
                for indice in indices:
                    candidato = terminais.widget(indice)
                    if not _qobject_valido(candidato):
                        continue
                    console = getattr(candidato, "console", None)
                    append_output = getattr(candidato, "append_output", None)
                    if (
                        _qobject_valido(console)
                        and callable(append_output)
                    ):
                        terminal_atual = candidato
                        terminais.setCurrentIndex(indice)
                        break

                if terminal_atual is None:
                    terminal_atual = terminais.add_new_terminal(
                        "powershell", project_path=caminho
                    )

                if _qobject_valido(terminal_atual):
                    console = getattr(terminal_atual, "console", None)
                    append_output = getattr(
                        terminal_atual, "append_output", None
                    )
                    if _qobject_valido(console) and callable(append_output):
                        terminais.setVisible(True)
                        append_output(f"=== Projeto ===\n{caminho}\n\n")
            except (AttributeError, RuntimeError, TypeError) as exc:
                log.aviso(
                    "mixin_projeto.py",
                    "_abrir_projeto_interno",
                    f"não foi possível selecionar um terminal válido: {exc!r}",
                )

        self.statusBar().showMessage(f"Projeto aberto: {os.path.basename(caminho)}")
        log.info(
            "mixin_projeto.py",
            "_abrir_projeto_interno",
            f"projeto preparado em {(time.perf_counter() - inicio_abertura) * 1000:.1f} ms",
        )
        QTimer.singleShot(0, self._registrar_diagnostico_layout)

        # Para o analisador anterior sem destruir QThread em execução.
        # quit() não interrompe os.walk() (sem event loop) — wait() pode timeout.
        # _threads_vivas_analisador garante que o objeto não seja GC'd enquanto
        # a OS thread ainda roda, independente de self._analisador_projeto ser
        # substituído (BUG-202807-13).
        _analisador_ant = getattr(self, '_analisador_projeto', None)
        if _analisador_ant is not None and _analisador_ant.isRunning():
            _analisador_ant.requestInterruption()
            _analisador_ant.wait(2000)

        self._analisador_projeto = _AnalisadorProjeto(caminho)
        self._analisador_projeto.concluido.connect(self._ao_analise_projeto_concluida)
        _threads_vivas_analisador.add(self._analisador_projeto)
        self._analisador_projeto.finished.connect(
            lambda t=self._analisador_projeto: _threads_vivas_analisador.discard(t)
        )
        self._analisador_projeto.start()

    # ── extensões reconhecidas como imagem ────────────────────────────

    _EXTENSOES_IMAGEM = {

        ".png", ".jpg", ".jpeg", ".bmp", ".gif",

        ".ico", ".webp", ".tiff", ".tif",

    }

    # ── extensão do editor de anotações hen ──────────────────────────
    _EXTENSOES_hen = {".hen"}

    # ── extensões que NÃO abrem no editor (binárias/executáveis) ─────
    _EXTENSOES_BLOQUEADAS = {
        # Executáveis
        ".exe", ".com", ".msi", ".dmg", ".deb", ".rpm",
        ".apk", ".ipa", ".appimage", ".installable", ".exec",
        # Bibliotecas compiladas
        ".dll", ".so", ".dylib", ".pyd",
        # Objetos / arquivos de ligação
        ".o", ".a", ".lib", ".obj",
        # Bytecode Python
        ".pyc", ".pyo",
        # Bytecode JVM
        ".class", ".jar",
        # Imagens de disco / firmware
        ".iso", ".img", ".vmdk", ".vhd", ".qcow2", ".bin",
        # Bancos de dados binários (SQLite e afins)
        ".db", ".db-shm", ".db-wal", ".db-journal",
        ".sqlite", ".sqlite3", ".sqlite-shm", ".sqlite-wal",
    }

    @property
    def git_disponivel(self) -> bool:
        return bool(getattr(self, "_git_disponivel", False))

    def arquivo_aberto(self, caminho: str) -> None:
        """FILE_TREE notifica o núcleo; o editor continua opcional."""
        self._abrir_arquivo_selecionado(caminho)

    def arquivo_renomeado(self, antigo: str, novo: str) -> None:
        tabs = getattr(self, "tabs", None)
        if tabs is not None and hasattr(tabs, "notificar_arquivo_renomeado"):
            tabs.notificar_arquivo_renomeado(antigo, novo)

    def arquivo_apagado(self, caminho: str) -> None:
        tabs = getattr(self, "tabs", None)
        if tabs is not None and hasattr(tabs, "notificar_arquivo_apagado"):
            tabs.notificar_arquivo_apagado(caminho)

    def _avisar_editor_indisponivel(self) -> None:
        erro = getattr(self.tabs, "_erro_motor_editor", None)
        mensagem = str(erro or "O motor EDITORES está desativado no perfil ativo.")
        self.statusBar().showMessage(mensagem, 6000)

    def abrir_arquivo(self, caminho: str = None):
        if not caminho:
            caminho, _ = QFileDialog.getOpenFileName(
                self, "Abrir", "",
                "Todos os arquivos (*);;Python (*.py);;JSON (*.json)",
                "Todos os arquivos (*)"
            )

        if caminho:
            if not getattr(self.tabs, "editor_disponivel", True):
                self._avisar_editor_indisponivel()
                return
            ext = os.path.splitext(caminho)[1].lower()

            if os.path.basename(os.path.normpath(caminho)).lower() in {
                "hen.log", "hen_exception.log", "hen_faulthandler.log",
            }:
                self.statusBar().showMessage("Logs internos nao podem ser abertos no editor", 3000)
                return

            if ext in self._EXTENSOES_BLOQUEADAS:
                self._avisar_extensao_bloqueada(caminho)
            elif ext in self._EXTENSOES_IMAGEM:
                self._abrir_visualizador_imagem(caminho)
            elif ext in self._EXTENSOES_hen:
                self._abrir_EDITORES_hen(caminho)
            else:
                self.tabs.add_new_tab(caminho)

    def _abrir_arquivo_selecionado(self, caminho: str):
        if not caminho or not os.path.isfile(caminho):
            return
        if not getattr(self.tabs, "editor_disponivel", True):
            self._avisar_editor_indisponivel()
            return

        if os.path.basename(os.path.normpath(caminho)).lower() in {
            "hen.log", "hen_exception.log", "hen_faulthandler.log",
        }:
            self.statusBar().showMessage("Logs internos nao podem ser abertos no editor", 3000)
            return

        # ── imagem → abre visualizador, não editor de texto ──────────

        ext = os.path.splitext(caminho)[1].lower()

        if ext in self._EXTENSOES_BLOQUEADAS:
            self._avisar_extensao_bloqueada(caminho)
            return

        if ext in self._EXTENSOES_IMAGEM:
            self._abrir_visualizador_imagem(caminho, preview=False)
            return

        if ext in self._EXTENSOES_hen:
            self._abrir_EDITORES_hen(caminho, preview=False)
            return

        _norm = lambda p: os.path.normcase(os.path.abspath(p)) if p else ""

        for indice, editor in self.tabs.editores.items():
            if _norm(getattr(editor, "file_path", None)) == _norm(caminho):
                # Duplo-clique: converte preview para permanente antes de ativar
                if self.tabs._preview_editor is editor:
                    self.tabs._converter_preview_para_permanente(editor)
                self.tabs.setCurrentIndex(indice)

                return

        self.tabs.add_new_tab(caminho)

    def _avisar_extensao_bloqueada(self, caminho: str):
        """Mostra popup para extensões binárias/executáveis e abre a pasta no Explorer."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup as HenPopup
        nome  = os.path.basename(caminho)
        ext   = os.path.splitext(caminho)[1].lower()
        pasta = os.path.dirname(caminho)
        dlg = HenPopup(
            f"Não é possível abrir  ·  {ext}",
            f"<b>{nome}</b> é um arquivo binário/executável e não pode ser aberto no editor de texto.",
            informativo="Clique em <b>Abrir pasta</b> para ver o arquivo no explorador do sistema.",
            botoes=[("Abrir pasta", True), ("Fechar", False)],
            tipo="aviso",
            parent=self,
        )
        dlg.exec()
        if dlg.resultado:
            QDesktopServices.openUrl(QUrl.fromLocalFile(pasta))

    def _abrir_visualizador_imagem(self, caminho: str, preview: bool = False):
        """Abre a imagem em aba do editor e os controles no terminal automaticamente."""

        try:
            VisualizadorImagem = self._motor_loader.carregar_modulo(
                "TERMINAIS", "visualizador_imagem"
            ).VisualizadorImagem
        except MotorIndisponivel as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        # reusar aba já aberta para o mesmo arquivo

        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)

            if isinstance(w, VisualizadorImagem) and w.caminho == caminho:
                if not preview and self.tabs._preview_editor is w:
                    self.tabs._preview_editor = None
                    self.tabs.currentChanged.emit(self.tabs.currentIndex())
                self.tabs.setCurrentIndex(i)

                self.terminal_tabs.abrir_aba_imagem_controles(caminho)

                return

        viewer = VisualizadorImagem(caminho)
        nome = os.path.basename(caminho)

        if preview:
            self.tabs.abrir_preview_widget(
                viewer,
                nome,
                "mdi.image",
                registrar_como_editor=False,
            )
        else:
            self.tabs.fechar_preview_sem_perguntar()
            self.tabs.add_new_tab_widget(viewer, nome, "mdi.image")

        # controles abrem automaticamente no terminal — igual ao JSON

        self.terminal_tabs.abrir_aba_imagem_controles(caminho)

    def _abrir_EDITORES_hen(self, caminho: str, preview: bool = False):
        """Abre arquivo .hen no EDITOREShen dedicado (nunca no EDITORES.py)."""
        try:
            EditorHen = self._motor_loader.carregar_modulo(
                "EDITORES", "Editor_hen"
            ).EditorHen
        except MotorIndisponivel as exc:
            self.statusBar().showMessage(str(exc), 6000)
            return
        from CONFIGURA_.gerenciador_tema import tema_global

        _norm = lambda p: os.path.normcase(os.path.abspath(p)) if p else ""

        # reusar aba já aberta para o mesmo arquivo
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, EditorHen) and _norm(getattr(w, 'file_path', None)) == _norm(caminho):
                if not preview and self.tabs._preview_editor is w:
                    self.tabs._preview_editor = None
                    self.tabs.currentChanged.emit(self.tabs.currentIndex())
                self.tabs.setCurrentIndex(i)
                return

        editor = EditorHen(editor_host=self._editor_host)
        if self.current_project_path:
            editor.set_projeto(self.current_project_path)
        editor.navegar_arquivo.connect(self.tabs.navegar_para_arquivo)
        editor.load_file(caminho)
        nome = os.path.basename(caminho)
        if preview:
            self.tabs.abrir_preview_widget(
                editor,
                nome,
                "mdi.note-text-outline",
                registrar_como_editor=True,
            )
        else:
            self.tabs.fechar_preview_sem_perguntar()
            self.tabs.add_new_tab_widget(
                editor,
                nome,
                "mdi.note-text-outline",
                registrar_como_editor=True,
            )

        # Ctrl+S → statusbar: "Salvo: nome.hen"
        editor.arquivo_salvo.connect(self._ao_salvar_editor_hen)

        # exportação → abre o .md gerado como nova aba
        editor.arquivo_exportado.connect(self._abrir_arquivo_selecionado)

    def _ao_salvar_editor_hen(self, caminho: str):
        """Atualiza a barra de status sem falhar durante o fechamento da janela."""
        try:
            self.statusBar().showMessage(
                f"Salvo: {os.path.basename(caminho)}", 3000
            )
        except RuntimeError:
            # A janela Qt pode já ter sido destruída durante o encerramento.
            return

    def _ao_trocar_aba_imagem(self):
        """Quando o editor troca para uma aba de imagem, atualiza o painel de controles."""

        if not getattr(self, "terminal_tabs", None):
            return
        try:
            VisualizadorImagem = self._motor_loader.carregar_modulo(
                "TERMINAIS", "visualizador_imagem"
            ).VisualizadorImagem
        except MotorIndisponivel:
            return
        widget = self.tabs.currentWidget()

        if isinstance(widget, VisualizadorImagem):
            self.terminal_tabs.abrir_aba_imagem_controles(widget.caminho)

    def abrir_janela_inicial(self):
        """Abre a tela de boas-vindas para ações de projeto."""
        self._abrir_picker_dialog()
    # ⚠️  except genérico vazio

    def salvar_arquivo(self):
        editor = self.tabs.get_current_editor()

        if not editor:
            return

        editor.save_file()

        caminho = getattr(editor, "file_path", None)

        if caminho and self._indexador:
            self._indexador.reindexar_arquivo(caminho)

            for e in self.tabs.editores.values():
                e._atualizar_code_lens()

        # ── Bidirecional: JSON salvo → recarregar TarefasExplorer vinculado ──

        if caminho and caminho.lower().endswith(".json"):
            try:
                _TE = self._motor_loader.carregar_modulo(
                    "TERMINAIS", "Tarefas.tarefas_explorer"
                ).TarefasExplorer
                import os as _os2
                for _i in range(self.terminal_tabs.count()):
                    _w = self.terminal_tabs.widget(_i)

                    if (isinstance(_w, _TE)

                            and _os2.path.normpath(getattr(_w, "_caminho", ""))

                            == _os2.path.normpath(caminho)):
                        _w._carregar()

                        break

            except Exception:
                pass

    # ══════════════════════════════════════════════════════════════════

    # Execução

    # ══════════════════════════════════════════════════════════════════

    def _pegar_python_projeto(self) -> str:
        """Retorna o python do .venv do projeto, ou '' se não existir."""
        host = getattr(self, "_terminal_host", None)
        if host is None:
            return ""
        executavel = host.python_executable(self.current_project_path)
        return "" if isinstance(executavel, CapabilityUnavailable) else executavel

    def _pegar_python_execucao(self) -> str:
        """O código do usuário só roda com o Python da .venv do projeto."""
        return self._pegar_python_projeto()

    def _abrir_pasta_projeto_no_explorer(self):
        """Abre a pasta do projeto atual no explorador de arquivos do SO."""

        caminho = self.current_project_path

        if not caminho or not os.path.isdir(caminho):
            self.statusBar().showMessage("Nenhum projeto aberto.", 3000)

            return

        if sys.platform == "win32":
            os.startfile(caminho)

        elif sys.platform == "darwin":
            subprocess.Popen(["open", caminho])

        else:
            subprocess.Popen(["xdg-open", caminho])

    def _ao_analise_projeto_concluida(self, dados: dict):
        pastas = dados.get("pastas", 0)

        arquivos = dados.get("arquivos", 0)

        extensoes = dados.get("extensao", {})

        ext_str = "  •  ".join(f"{k}({v})" for k, v in sorted(extensoes.items()))

        self._lbl_projeto_info.setText(

            f"Pastas: {pastas}  |  Arq: {arquivos}  |  {ext_str}"

        )
    def _restaurar_ou_picker(self) -> None:  # IMP-08
        """
        Fallback defensivo para uma MainWindow criada sem projeto.

        O caminho normal sem projeto é tratado por main.py, que abre o
        JanelaPicker leve antes de construir a MainWindow. Se algum chamador
        antigo construir a janela diretamente, usa o mesmo picker não-modal.
        """
        self._abrir_picker_dialog()
