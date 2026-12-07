"""MixinTerminalDebug — execução, debug, breakpoints e terminal.

Parte do pacote main_window/ — ver main_window/__init__.py.
Gerado a partir da divisão de main_window.py (arquivo único de 4607 linhas).
"""


import atexit
import os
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
from _NUCLEO_.contratos import CapabilityUnavailable
from PySide6.QtGui import QTextCursor, QPainter, QColor, QBrush, QPainterPath, QRegion, QAction, QKeySequence, QPen
from PySide6.QtCore import QEvent, QRectF
from PySide6.QtCore import Qt, QTimer, QSize, QThread, Signal, QSettings
from ..tab_widget import TabWidget
from ..terminal_tab_widget import TerminalTabWidget

from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.gerenciador_configurar import config_global
from _NUCLEO_.APP.GerenciadorAbas_AutoSalve import GerenciadorAbas_AutoSalve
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

    BORDA_CONTORNO_UI)

from ..barra_aba_topo import BarraTitulo
from ..barra_lateral_direita import BarraLateralDireita



class MixinTerminalDebug:
    """execução, debug, breakpoints e terminal.

    Mixin combinado em MainWindow — depende dos atributos criados por
    MainWindowBase.__init__/_montar_ui (self.tabs, self.painel_arquivos, etc.)."""

    def executar_codigo(self):
        """Executa o código do editor atual no terminal."""

        if (not getattr(self.tabs, "editor_disponivel", False)
                or not self.terminal_tabs.terminal_disponivel):
            self.statusBar().showMessage(
                "A execução requer os motores EDITORES e TERMINAIS.", 5000
            )
            return

        editor = self.tabs.get_current_editor()

        if not editor:
            terminal = self.terminal_tabs.obter_ou_criar_saida(nome="Saída")

            terminal.append_output("Erro: nenhum editor aberto!\n")

            return

        codigo = editor.toPlainText()

        if not codigo.strip():
            terminal = self.terminal_tabs.obter_ou_criar_saida(nome="Saída")

            terminal.append_output("Erro: o arquivo está vazio!\n")

            return

        # Definir nome e arquivo_exec ANTES de usar

        if editor.file_path:
            arquivo_exec = editor.file_path
            if editor.document().isModified() and not editor.save_file(sincrono=True):
                self.statusBar().showMessage(
                    "Run cancelado: não foi possível salvar o arquivo atual.",
                    5000,
                )
                return

            nome = os.path.basename(arquivo_exec)

        else:
            nome = "temp.py"

            with tempfile.NamedTemporaryFile(

                mode="w", suffix=".py", delete=False, encoding="utf-8"

            ) as f:
                f.write(codigo)

                arquivo_exec = f.name

        # Despacha para ExecutorTerminal se a linguagem suporta execucao nativa

        if editor.file_path:
            _ext_exec = os.path.splitext(arquivo_exec)[1].lower()

            _gp = self._motor_loader.carregar_modulo(
                "EDITORES", "Mult_Linguas"
            ).get_provider
            _pv = _gp(_ext_exec)

            _run_exts = _pv.run_extensoes if _pv.run_extensoes else _pv.extensions

            if _pv.can_run and _ext_exec in _run_exts:
                self.terminal_tabs.abrir_executor_terminal(_pv.name, arquivo_exec)

                self.statusBar().showMessage(f"Executando: {nome}")

                return

            if _pv.name != 'Python':
                return  # linguagem sem executor — F1 silencioso

        # Agora sim: criar/obter terminal com nome definido

        terminal_run = self.terminal_tabs.obter_ou_criar_saida(nome=nome)

        if not getattr(terminal_run, "_nav_conectado", False):
            terminal_run.navegar_para_erro.connect(self._ao_navegar_erro_terminal)

            terminal_run._nav_conectado = True

        terminal_run.clear()

        terminal_run.imprimir_separador(nome)

        try:
            iniciado = terminal_run.executar_python(
                arquivo_exec,
                python_path=self._pegar_python_execucao(),
                working_directory=self.current_project_path,
            )
            if iniciado:
                self.statusBar().showMessage(f"Executando: {nome}")
            else:
                self.statusBar().showMessage(
                    "Run interrompido: crie a .venv do projeto para executar.",
                    5000,
                )

        finally:
            if not editor.file_path:
                atexit.register(

                    lambda p=arquivo_exec: os.path.exists(p) and os.remove(p)

                )

    def _iniciar_debug(self):
        if not self.terminal_tabs.terminal_disponivel:
            self.statusBar().showMessage(
                "O motor TERMINAIS está desativado no perfil ativo.", 5000
            )
            return
        """

        Abre o painel de depuração e inicia uma sessão real com debugpy.

        Chamado ao clicar no botão 🐛 da barra de terminais.

        """

        editor  = self.tabs.get_current_editor()

        arquivo = (editor.file_path or "") if editor else ""

        painel  = self.terminal_tabs.abrir_aba_debug(arquivo=arquivo)

        if not editor:
            self.statusBar().showMessage("Depurador: nenhum editor aberto")

            return

        if not arquivo:
            self.statusBar().showMessage(

                "Depurador: salve o arquivo antes de iniciar uma sessão"

            )

            return

        python_path = self._pegar_python_execucao()
        if not python_path:
            QMessageBox.warning(
                self,
                "Python não encontrado",
                "Este projeto precisa de uma .venv própria para executar ou depurar. "
                "A venv global fornece apenas módulos opcionais; ela não substitui "
                "o Python do projeto.",
            )
            return

        bps = editor.area_numeros.get_breakpoints() if editor else set()

        painel.iniciar_sessao(arquivo=arquivo, python_path=python_path, breakpoints=bps)

        self.statusBar().showMessage(

            f"Depurador iniciando: {os.path.basename(arquivo)}"

        )

    def _ao_navegar_erro_terminal(self, caminho: str, linha: int):
        """Clique em traceback do terminal Run → abre arquivo na linha do erro."""

        if not caminho:
            return

        for indice, editor in self.tabs.editores.items():
            if getattr(editor, "file_path", None) == caminho:
                self.tabs.setCurrentIndex(indice)

                editor.ir_para_linha(linha)

                editor.setFocus()

                return

        editor = self.tabs.add_new_tab(caminho)

        QTimer.singleShot(450, lambda: (editor.ir_para_linha(linha), editor.setFocus()))

    def _ao_indexar_concluido(self, resumo: dict):
        """CodeLens de todos os editores após indexação completa em background."""

        for editor in self.tabs.editores.values():
            editor._atualizar_code_lens()

    def _ir_para_linha_no_editor(self, linha: int):
        editor = self.tabs.get_current_editor()

        if editor:
            editor.ir_para_linha(linha)

            editor.setFocus()

    # ══════════════════════════════════════════════════════════════════

    # Edição básica

    # ══════════════════════════════════════════════════════════════════

    # ⚠️  except genérico vazio

    def _ao_trocar_aba_cursor(self, _=None):
        """Conecta o signal cursorPositionChanged do editor ativo ao label Ln/Col."""

        # desconecta o editor ANTERIOR antes de trocar

        editor_anterior = getattr(self, "_editor_cursor_ativo", None)

        if editor_anterior is not None:
            try:
                editor_anterior.cursorPositionChanged.disconnect(

                    self._atualizar_lbl_cursor

                )

            except Exception:
                pass

        editor = self.tabs.get_current_editor()

        if not editor:
            self._editor_cursor_ativo = None

            return

        self._editor_cursor_ativo = editor

        editor.cursorPositionChanged.connect(self._atualizar_lbl_cursor)

        self._atualizar_lbl_cursor()

    def _atualizar_lbl_cursor(self):
        editor = self.tabs.get_current_editor()

        if not editor:
            return

        cursor = editor.textCursor()

        linha = cursor.blockNumber() + 1

        col = cursor.columnNumber() + 1

    def _atualizar_gutter_pos_commit(self):
        """Atualiza a barra git do gutter após um commit, re-executando git diff HEAD."""

        editor = getattr(self, "_editor_cursor_ativo", None)

        if editor and hasattr(editor, "_iniciar_diff_gutter"):
            editor._iniciar_diff_gutter()

    # ⚠️  except genérico vazio

    def _ao_trocar_aba_breakpoint(self, _=None):
        """Reconecta o sinal breakpoint_clicado ao trocar de aba do editor."""

        editor_ant = getattr(self, '_editor_bp_ativo', None)

        if editor_ant is not None:
            try:
                editor_ant.area_numeros.breakpoint_clicado.disconnect(

                    self._ao_breakpoint_clicado

                )

            except Exception:
                pass

        editor = self.tabs.get_current_editor()

        if not editor:
            self._editor_bp_ativo = None

            return

        self._editor_bp_ativo = editor

        editor.area_numeros.breakpoint_clicado.connect(self._ao_breakpoint_clicado)

    def _ao_breakpoint_clicado(self, _linha: int):
        """

        Chamado quando o usuario clica na margem da calha para toggle de breakpoint.

        Sincroniza os breakpoints com o depurador ativo (se houver sessao em curso).

        """

        editor = self.tabs.get_current_editor()

        if not editor:
            return

        editor._salvar_estado_arquivo()

        painel_dbg = self.terminal_tabs.painel_debug_ativo()

        if painel_dbg is None:
            return

        arquivo = getattr(editor, 'file_path', '') or ''

        bps = editor.area_numeros.get_breakpoints()

        painel_dbg.sincronizar_breakpoints(arquivo, bps)

    def abrir_executavel_config(self, modo="executavel"):
        """Abre ou reutiliza a configuração sem iniciar o build automaticamente."""
        from LOG_.log import log

        if not self.terminal_tabs.terminal_disponivel:
            self.statusBar().showMessage(
                "A configuração do executável depende do motor TERMINAIS."
            )
            log.erro(
                "mixin_terminal_debug.py",
                "abrir_executavel_config",
                "o motor TERMINAIS não está disponível",
            )
            return
        if not self._motor_loader.motor_ativo("EXECUTAVEL"):
            self.statusBar().showMessage(
                "O motor EXECUTAVEL está desativado no perfil ativo.", 5000
            )
            log.erro(
                "mixin_terminal_debug.py",
                "abrir_executavel_config",
                "o motor EXECUTAVEL está desativado no perfil ativo",
            )
            return
        resultado_aba = self.painel_git.mostrar_executavel()
        if isinstance(resultado_aba, CapabilityUnavailable):
            self.statusBar().showMessage(resultado_aba.message, 5000)
            log.erro(
                "mixin_terminal_debug.py",
                "abrir_executavel_config",
                resultado_aba.message,
            )
            return
        projeto = getattr(self, "current_project_path", None)
        if not projeto or not os.path.isdir(projeto):
            QMessageBox.warning(self, "Projeto não selecionado", "Abra um projeto primeiro.")
            log.erro(
                "mixin_terminal_debug.py",
                "abrir_executavel_config",
                "não há um projeto ativo válido",
            )
            return

        try:
            obter_arquivo_config = self._motor_loader.carregar_modulo(
                "EXECUTAVEL", "config"
            ).obter_arquivo_config
            ExecutavelExplorer = self._motor_loader.carregar_modulo(
                "EXECUTAVEL", "executavel_explorer"
            ).ExecutavelExplorer
        except Exception as exc:
            self.statusBar().showMessage(
                f"Não foi possível carregar o motor EXECUTAVEL: {exc}", 7000
            )
            log.erro(
                "mixin_terminal_debug.py",
                "abrir_executavel_config",
                f"falha ao carregar o painel de build: {exc!r}",
            )
            return

        caminho = obter_arquivo_config(projeto)
        painel = getattr(self.painel_git, "executavel", None)
        for i in range(self.terminal_tabs.count()):
            widget = self.terminal_tabs.widget(i)
            projeto_widget = getattr(widget, "_project_path", None)
            mesmo_projeto = (
                projeto_widget
                and os.path.normcase(os.path.abspath(projeto_widget))
                == os.path.normcase(os.path.abspath(projeto))
            )
            if isinstance(widget, ExecutavelExplorer) and (
                widget._caminho == caminho or mesmo_projeto
            ):
                widget.set_projeto(projeto)
                widget._recarregar_se_necessario()
                widget.set_modo(modo)
                self.terminal_tabs.setCurrentIndex(i)
                self.terminal_tabs.setVisible(True)
                widget.setFocus()
                return

        explorer = ExecutavelExplorer(
            caminho,
            painel_executavel=painel,
            host=self._executable_host,
            projeto_path=projeto,
            modo=modo,
        )
        indice = self.terminal_tabs.addTab(
            explorer,
            icone_tema("mdi.package-variant-closed"),
            "Executável",
        )
        self.terminal_tabs.setCurrentIndex(indice)
        self.terminal_tabs.setVisible(True)
        explorer.setFocus()

    def alternar_terminal(self):
        self.terminal_tabs.setVisible(not self.terminal_tabs.isVisible())

    def novo_terminal(self):
        self.terminal_tabs.add_new_terminal("powershell")

        self.terminal_tabs.setVisible(True)

    def fechar_terminal_ativo(self):
        self.terminal_tabs.fechar_aba(self.terminal_tabs.currentIndex())

    def limpar_terminal_ativo(self):
        terminal = self.terminal_tabs.terminal_ativo()

        if terminal:
            if hasattr(terminal, "clear_terminal"):
                terminal.clear_terminal()

            elif hasattr(terminal, "clear"):
                terminal.clear()

    def abrir_painel_erros(self):
        self.statusBar().showMessage(
            "O painel de erros não está disponível nesta versão.", 5000
        )

    # ══════════════════════════════════════════════════════════════════

    # Tarefas

    # ══════════════════════════════════════════════════════════════════

    def tarefa_criar_venv(self):
        if not self.current_project_path:
            QMessageBox.warning(self, "Aviso", "Abra um projeto primeiro.")

            return

        venv_path = os.path.join(self.current_project_path, ".venv")
        if os.path.exists(venv_path):
            QMessageBox.warning(
                self,
                "Virtualenv já existe",
                "A pasta .venv já existe. Por segurança, a ação não tentará "
                "recriá-la pelo terminal, que pode estar usando o Python dessa "
                "mesma virtualenv. Inspecione o ambiente antes de qualquer "
                "reconstrução.",
            )
            return

        worker_atual = getattr(self, "_worker_criar_venv", None)
        if worker_atual is not None and worker_atual.isRunning():
            self.statusBar().showMessage("A virtualenv já está sendo criada.", 4000)
            return

        from COMPARTILHADO_.processos.venv_projeto import python_global_sistema
        python_base = python_global_sistema()
        if not python_base:
            QMessageBox.warning(
                self,
                "Python não encontrado",
                "Não encontrei um Python global no PATH para criar a .venv.",
            )
            return

        from _NUCLEO_.APP.Main_window.workers import _CriadorVenv
        worker = _CriadorVenv(self.current_project_path, python_base)
        self._worker_criar_venv = worker
        worker.progresso.connect(self.statusBar().showMessage)

        def _venv_criada(caminho: str) -> None:
            for indice in range(self.terminal_tabs.count()):
                terminal = self.terminal_tabs.widget(indice)
                if hasattr(terminal, "set_project_path"):
                    terminal.set_project_path(caminho)
            self.statusBar().showMessage("Virtualenv do projeto criada.", 5000)

        worker.concluido.connect(_venv_criada)
        worker.erro.connect(
            lambda mensagem: QMessageBox.critical(
                self, "Falha ao criar virtualenv", mensagem
            )
        )
        worker.finished.connect(
            lambda: setattr(self, "_worker_criar_venv", None)
        )
        worker.start()

    def tarefa_ativar_venv(self):
        if not self.current_project_path:
            QMessageBox.warning(self, "Aviso", "Abra um projeto primeiro.")

            return

        if not self._pegar_python_projeto():
            QMessageBox.warning(
                self,
                "Virtualenv ausente",
                "Crie a .venv do projeto antes de atualizar o pip.",
            )
            return

        t = self.terminal_tabs.terminal_ativo()

        if t and hasattr(t, "enviar_comando"):
            t.enviar_comando("python -m pip install --upgrade pip setuptools wheel")
