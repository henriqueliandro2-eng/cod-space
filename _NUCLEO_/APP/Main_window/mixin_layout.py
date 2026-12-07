"""MixinLayout — toggles de painéis, persistência de layout e menu Projeto.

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
from PySide6.QtGui import QTextCursor, QPainter, QColor, QBrush, QPainterPath, QRegion, QAction, QKeySequence, QPen
from PySide6.QtCore import QEvent, QRectF
from PySide6.QtCore import Qt, QTimer, QSize, QThread, Signal, QSettings
from ..tab_widget import TabWidget
from ..terminal_tab_widget import TerminalTabWidget

from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.gerenciador_configurar import config_global
from _NUCLEO_.APP.GerenciadorAbas_AutoSalve import GerenciadorAbas_AutoSalve
from ..layout_utils import tamanhos_splitter_validos
from ..window_geometry import tamanhos_splitter_para_janela
from CONFIGURA_ import (
    TITULO_APP,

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

    ATALHO_PAINEL_ARQUIVOS,

    ATALHO_PAINEL_IA,

    ATALHO_ABRIR_NAVEGADOR,

    ATALHO_NUCLEO,

    ATALHO_EXECUTORES,

    ATALHO_EXECUTAVEL,

    PASTA_PROJETOS,

    PASTA_APPDATA,

    ARQUIVO_CONFIG,

    ARQUIVO_ATALHOS,

    ARQUIVO_NUCLEO,

    ARQUIVO_EXECUTORES,

    ARQUIVO_TEMA,

    COR_SUCESSO,

    COR_INFO,

    COR_AVISO,

    COR_CINZA_TEXTO,

    BORDA_CONTORNO_UI,

)

from ..barra_aba_topo import BarraTitulo
from ..barra_lateral_direita import BarraLateralDireita



from .base import ARQUIVO_AUTOCOMPLETE


class MixinLayout:
    """toggles de painéis, persistência de layout e menu Projeto.

    Mixin combinado em MainWindow — depende dos atributos criados por
    MainWindowBase.__init__/_montar_ui (self.tabs, self.painel_arquivos, etc.)."""

    def alternar_painel_arquivos(self):
        """Ctrl+Shift+P — Mostra, oculta ou foca a árvore permanente."""

        visivel = not self.painel_arquivos.isVisible()

        self.painel_arquivos.setVisible(visivel)

        # Recolhe/expande a coluna esquerda inteira conforme ambos os painéis

        git_vis = self.painel_git.isVisible()

        self._coluna_esquerda.setVisible(visivel or git_vis)

        if hasattr(self, "_acao_painel_arquivos"):
            self._acao_painel_arquivos.setChecked(visivel)
        # Foca a arvore de arquivos ao abrir (setas funcionam)
        if visivel and hasattr(self.painel_arquivos, "_tree"):
            QTimer.singleShot(50, self.painel_arquivos._tree.setFocus)

    def alternar_painel_ia(self):
        """Mostra/foca ou oculta o painel de IA quando o motor está ativo."""
        if not self._motor_loader.motor_ativo("INTELIGENCIA_ARTIFICIAL"):
            self.statusBar().showMessage(
                "O motor INTELIGENCIA_ARTIFICIAL está desativado no perfil ativo.",
                5000,
            )
            return
        card = getattr(self, "_card_ia", None)
        if card is None:
            self.statusBar().showMessage(
                "O painel de IA não está disponível nesta janela.", 5000
            )
            return

        visivel = not card.isVisible()
        if visivel and not getattr(self, "_paineis_ia_carregados", False):
            if not self._carregar_paineis_inteligencia():
                self.statusBar().showMessage(
                    "O painel de IA não pôde ser inicializado nesta sessão.",
                    5000,
                )
                return
        card.setVisible(visivel)
        lateral = getattr(self, "_barra_lateral_direita", None)
        set_ia_visivel = getattr(lateral, "set_ia_visivel", None)
        if callable(set_ia_visivel):
            set_ia_visivel(visivel)
        if visivel:
            painel_ia = getattr(self, "painel_ia", None)
            if painel_ia is not None:
                QTimer.singleShot(0, painel_ia.setFocus)
        else:
            editor = self._editor_focado() or self.tabs.get_current_editor()
            if editor is not None:
                editor.setFocus()

    def abrir_navegador(self):
        """Abre ou foca a aba do navegador e seleciona a barra de endereço."""
        host = getattr(self, "_navegador_host", None)
        abrir = getattr(host, "abrir_ou_focar", None)
        if not callable(abrir):
            self.statusBar().showMessage(
                "O host do navegador não está disponível nesta sessão.", 5000
            )
            return
        abrir()

    def _garantir_paineis_workspace_visiveis(self) -> None:
        """Mostra os painéis padrão quando o projeto ainda não tem uma sessão."""
        self.painel_arquivos.show()
        self.painel_git.show()
        self._coluna_esquerda.show()
        self.terminal_tabs.show()

        if hasattr(self, "_acao_painel_arquivos"):
            self._acao_painel_arquivos.setChecked(True)
        if hasattr(self, "_acao_painel_git"):
            self._acao_painel_git.setChecked(True)

        for splitter, padroes, indice, minimo in (
            (
                self._splitter_principal,
                self._tamanhos_splitter_padrao(
                    self._splitter_principal,
                    SPLITTER_PRINCIPAL,
                    (0.18, 0.62, 0.20),
                    horizontal=True,
                ),
                0,
                180,
            ),
            (
                self._splitter_col1,
                self._tamanhos_splitter_padrao(
                    self._splitter_col1,
                    SPLITTER_COL1,
                    (0.74, 0.26),
                    horizontal=False,
                ),
                1,
                120,
            ),
            (
                self._splitter_col2,
                self._tamanhos_splitter_padrao(
                    self._splitter_col2,
                    SPLITTER_COL2,
                    (0.74, 0.26),
                    horizontal=False,
                ),
                1,
                120,
            ),
        ):
            if splitter.count() <= indice:
                continue
            tamanhos = splitter.sizes()
            if len(tamanhos) <= indice or tamanhos[indice] < minimo:
                if len(padroes) == splitter.count():
                    splitter.setSizes(list(padroes))

        if hasattr(self.painel_arquivos, "_tree"):
            QTimer.singleShot(50, self.painel_arquivos._tree.setFocus)

    def alternar_painel_git(self):
        """Ctrl+Shift+G — Mostra/oculta o painel do Git (controle de versão)."""

        visivel = not self.painel_git.isVisible()

        self.painel_git.setVisible(visivel)

        # Recolhe/expande a coluna esquerda inteira conforme ambos os painéis

        arq_vis = self.painel_arquivos.isVisible()

        self._coluna_esquerda.setVisible(visivel or arq_vis)

        if hasattr(self, "_acao_painel_git"):
            self._acao_painel_git.setChecked(visivel)

    # ══════════════════════════════════════════════════════════════════
    # IMP-09: Persistência de layout (visibilidade dos painéis + splitters)
    # ══════════════════════════════════════════════════════════════════

    def _tamanhos_splitter_padrao(
        self,
        splitter,
        fallback,
        proporcoes,
        *,
        horizontal,
    ) -> list[int]:
        return tamanhos_splitter_para_janela(
            self,
            splitter,
            fallback,
            proporcoes,
            horizontal=horizontal,
        )

    def _aplicar_tamanhos_splitter_padrao(self) -> None:
        """Aplica proporções do tamanho real da janela antes de restaurar estado."""
        for splitter, fallback, proporcoes, horizontal in (
            (
                self._splitter_principal,
                SPLITTER_PRINCIPAL,
                (0.18, 0.62, 0.20),
                True,
            ),
            (
                self._splitter_col1,
                SPLITTER_COL1,
                (0.74, 0.26),
                False,
            ),
            (
                self._splitter_col2,
                SPLITTER_COL2,
                (0.74, 0.26),
                False,
            ),
        ):
            if splitter.count() == len(fallback):
                splitter.setSizes(
                    self._tamanhos_splitter_padrao(
                        splitter,
                        fallback,
                        proporcoes,
                        horizontal=horizontal,
                    )
                )

    def _restaurar_layout_paineis(self) -> None:
        """
        Restaura visibilidade de File Tree / Git / Terminal / IA e os
        tamanhos dos 3 splitters, salvos em layout.json na última vez que a
        IDE fechou. Chamado sempre no boot (Página Inicial ou não) — a
        disposição dos painéis é do usuário, não do projeto.
        """
        import json
        from CONFIGURA_ import ARQUIVO_LAYOUT, PASTA_APPDATA
        from COMPARTILHADO_.APPDATA import appdata
        caminho_layout = appdata.caminho_leitura(
            ARQUIVO_LAYOUT,
            os.path.join(PASTA_APPDATA, "layout.json"),
            validar_json=True,
        )
        if not os.path.isfile(caminho_layout):
            return

        try:
            with open(caminho_layout, encoding="utf-8") as f:
                dados = json.load(f)
        except Exception:
            return
        if not isinstance(dados, dict):
            return

        paineis = dados.get("paineis")
        if isinstance(paineis, dict):
            arquivos_visiveis = bool(paineis.get("arquivos", True))
            git_visivel = bool(paineis.get("git", True))
            self.painel_arquivos.setVisible(arquivos_visiveis)
            self.painel_git.setVisible(git_visivel)
            self._coluna_esquerda.setVisible(arquivos_visiveis or git_visivel)
            self.terminal_tabs.setVisible(bool(paineis.get("terminal", True)))
            if hasattr(self, "_acao_painel_arquivos"):
                self._acao_painel_arquivos.setChecked(arquivos_visiveis)
            if hasattr(self, "_acao_painel_git"):
                self._acao_painel_git.setChecked(git_visivel)

        splitters = dados.get("splitters")
        if isinstance(splitters, dict):
            for chave, splitter, padrao, minimos in (
                (
                    "principal",
                    self._splitter_principal,
                    self._tamanhos_splitter_padrao(
                        self._splitter_principal,
                        SPLITTER_PRINCIPAL,
                        (0.18, 0.62, 0.20),
                        horizontal=True,
                    ),
                    ((0, 180), (1, 400)),
                ),
                (
                    "col1",
                    self._splitter_col1,
                    self._tamanhos_splitter_padrao(
                        self._splitter_col1,
                        SPLITTER_COL1,
                        (0.74, 0.26),
                        horizontal=False,
                    ),
                    ((0, 160), (1, 120)),
                ),
                (
                    "col2",
                    self._splitter_col2,
                    self._tamanhos_splitter_padrao(
                        self._splitter_col2,
                        SPLITTER_COL2,
                        (0.74, 0.26),
                        horizontal=False,
                    ),
                    ((0, 300), (1, 120)),
                ),
            ):
                tamanhos = splitters.get(chave)
                valores = tamanhos_splitter_validos(
                    tamanhos, splitter.count(), padrao, minimos
                )
                splitter.setSizes(valores)

    def _registrar_diagnostico_layout(self) -> None:
        """Registra visibilidade e geometria efetivas após abrir um projeto."""
        from LOG_.log import log

        log.info(
            "mixin_layout.py",
            "_registrar_diagnostico_layout",
            f"Layout após abertura do projeto: {self.current_project_path}",
        )

        paineis = (
            ("Árvore de Arquivos", self.painel_arquivos),
            ("Git", self.painel_git),
            ("Editor", self.tabs),
            ("Terminal", self.terminal_tabs),
            ("Painel Direito", self._card_ia),
        )
        for nome, painel in paineis:
            log.info(
                "mixin_layout.py",
                "_registrar_diagnostico_layout",
                f"{nome}: visivel={painel.isVisible()} "
                f"tamanho={painel.width()}x{painel.height()}",
            )

        splitters = (
            ("principal", self._splitter_principal),
            ("col1", self._splitter_col1),
            ("col2", self._splitter_col2),
            ("editor", self._splitter_editor),
        )
        for nome, splitter in splitters:
            log.info(
                "mixin_layout.py",
                "_registrar_diagnostico_layout",
                f"QSplitter {nome}: tamanhos={splitter.sizes()}",
            )

    # ⚠️  except genérico vazio
    def _salvar_layout_paineis(self) -> None:
        """
        Persiste visibilidade dos painéis + tamanhos dos splitters em
        layout.json — chamado no closeEvent, junto com salvar_sessao().
        Faz merge com o conteúdo existente (tema/tema_json salvos pela
        barra de título) em vez de sobrescrever o arquivo inteiro.
        """
        import json
        from CONFIGURA_ import ARQUIVO_LAYOUT, PASTA_APPDATA
        from COMPARTILHADO_.APPDATA import appdata
        dados = {}
        caminho_layout = appdata.caminho_leitura(
            ARQUIVO_LAYOUT,
            os.path.join(PASTA_APPDATA, "layout.json"),
            validar_json=True,
        )
        if os.path.isfile(caminho_layout):
            try:
                with open(caminho_layout, encoding="utf-8") as f:
                    _lido = json.load(f)
                if isinstance(_lido, dict):
                    dados = _lido
            except Exception:
                dados = {}

        try:
            dados["paineis"] = {
                "arquivos": self.painel_arquivos.isVisible(),
                "git":      self.painel_git.isVisible(),
                "terminal": self.terminal_tabs.isVisible(),
                }
            dados["splitters"] = {
                "principal": self._splitter_principal.sizes(),
                "col1":      self._splitter_col1.sizes(),
                "col2":      self._splitter_col2.sizes(),
            }
            dados["maximizado"] = bool(self.isMaximized())
            monitor = self.screen()
            dados["monitor"] = monitor.name() if monitor is not None else None
            geometria = (
                self.normalGeometry()
                if self.isMaximized()
                else self.geometry()
            )
            dados["geometria"] = [
                geometria.x(),
                geometria.y(),
                geometria.width(),
                geometria.height(),
            ]
            os.makedirs(os.path.dirname(ARQUIVO_LAYOUT), exist_ok=True)
            with open(ARQUIVO_LAYOUT, "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def alternar_tela_cheia(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ══════════════════════════════════════════════════════════════════

    # Menu Projeto — Ctrl+1 a Ctrl+6

    # ══════════════════════════════════════════════════════════════════

    def abrir_tarefas_projeto(self):
        if not self.current_project_path:
            QMessageBox.information(self, "Aviso", "Nenhum projeto aberto.")

            return

        pasta = os.path.join(self.current_project_path, ".hen")

        os.makedirs(pasta, exist_ok=True)

        caminho = os.path.join(pasta, "tarefas.json")

        if not os.path.exists(caminho):
            import json as _json
            with open(caminho, "w", encoding="utf-8") as _f:
                _json.dump([], _f)

        # O atalho deve abrir as duas interfaces: o JSON no editor e o
        # Explorer no painel inferior. A troca para o JSON dispara o
        # roteamento automático, que reutiliza o Explorer se ele já existir.
        self.tabs.add_new_tab(caminho)
        self._abrir_tarefas_explorer(caminho, "projeto")

    def abrir_arquivo_atalhos(self):
        self.tabs.add_new_tab(ARQUIVO_ATALHOS)

    def abrir_nucleo_config(self):
        if not os.path.isfile(ARQUIVO_NUCLEO):
            self.statusBar().showMessage(
                f"nucleo.json não encontrado: {ARQUIVO_NUCLEO}", 5000
            )
            return
        self.tabs.add_new_tab(ARQUIVO_NUCLEO)

    def abrir_executores(self):
        if not os.path.isfile(ARQUIVO_EXECUTORES):
            self.statusBar().showMessage(
                f"executores.json não encontrado: {ARQUIVO_EXECUTORES}", 5000
            )
            return
        self.tabs.add_new_tab(ARQUIVO_EXECUTORES)

    def abrir_arquivo_configuracoes(self):
        barra = getattr(self, "_barra_aba_topo", None)
        tema_ativo = getattr(barra, "_tema_json_atual", "") if barra else ""
        if not tema_ativo or not os.path.isfile(tema_ativo):
            tema_ativo = os.path.join(PASTA_APPDATA, "temas", "tema_padrao.json")
        self.tabs.add_new_tab(tema_ativo)

    def abrir_tarefas(self):
        from CONFIGURA_ import ARQUIVO_TAREFAS_GLOBAIS
        caminho = ARQUIVO_TAREFAS_GLOBAIS

        os.makedirs(os.path.dirname(caminho), exist_ok=True)

        if not os.path.exists(caminho):
            import json as _json
            with open(caminho, "w", encoding="utf-8") as _f:
                _json.dump([], _f)

        # Mesmo fluxo das tarefas locais: editor + Explorer, sem duplicar
        # a aba do Explorer quando o roteamento automático já a criou.
        self.tabs.add_new_tab(caminho)
        self._abrir_tarefas_explorer(caminho, "global")

    def _abrir_tarefas_explorer(self, caminho: str, modo: str) -> None:
        """Abre (ou foca) o TarefasExplorer no painel de terminal.

        O JSON é aberto pelo handler do atalho antes desta função. A troca
        para a aba do editor pode criar o Explorer pelo roteamento automático;
        por isso esta função sempre procura e reutiliza a instância vinculada
        ao mesmo caminho antes de criar uma nova.
        """

        if not self.terminal_tabs.terminal_disponivel:
            self.statusBar().showMessage(
                "O motor TERMINAIS está desativado no perfil ativo.", 5000
            )
            return
        TarefasExplorer = self._motor_loader.carregar_modulo(
            "TERMINAIS", "Tarefas.tarefas_explorer"
        ).TarefasExplorer
        from COMPARTILHADO_.UTILITARIOS.icones import icone_tema as _icone_te
        for i in range(self.terminal_tabs.count()):
            w = self.terminal_tabs.widget(i)

            if (
                isinstance(w, TarefasExplorer)
                and os.path.normcase(os.path.abspath(getattr(w, "_caminho", "")))
                == os.path.normcase(os.path.abspath(caminho))
            ):
                self.terminal_tabs.setCurrentIndex(i)

                w._recarregar_se_necessario()

                return

        nome_aba = "Tarefas Globais" if modo == "global" else "Tarefas Locais"

        explorer = TarefasExplorer(
            caminho=caminho,
            modo=modo,
            terminal_host=getattr(self, "_terminal_host", None),
        )

        idx = self.terminal_tabs.addTab(

            explorer, _icone_te("mdi.lightning-bolt-outline"), nome_aba

        )

        self.terminal_tabs.setCurrentIndex(idx)

        self.terminal_tabs.setVisible(True)

    def abrir_autocomplete(self):
        if not os.path.exists(ARQUIVO_AUTOCOMPLETE):
            QMessageBox.warning(

                self,

                "Arquivo não encontrado",

                f"autocomplete.json não encontrado em:\n{ARQUIVO_AUTOCOMPLETE}",

            )

            return

        self.tabs.add_new_tab(ARQUIVO_AUTOCOMPLETE)

    def abrir_configurar(self):
        if not os.path.exists(ARQUIVO_CONFIG):
            QMessageBox.warning(

                self,

                "Arquivo não encontrado",

                f"configurar.json não encontrado em:\n{ARQUIVO_CONFIG}",

            )

            return

        self.tabs.add_new_tab(ARQUIVO_CONFIG)
