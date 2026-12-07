"""Threads de background (criação de venv, análise de projeto) e helpers.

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
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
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
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from COMPARTILHADO_.THREAD.diagnostico_workers import ensure_task, event

# Mantém referências a _AnalisadorProjeto até finished — evita GC prematuro
# quando mixin_projeto substitui a referência antes de run() retornar (BUG-202807-13).
_threads_vivas_analisador: set = set()
from ..tab_widget import TabWidget
from ..terminal_tab_widget import TerminalTabWidget

from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.gerenciador_configurar import config_global
from _NUCLEO_.APP.GerenciadorAbas_AutoSalve import GerenciadorAbas_AutoSalve
from CONFIGURA_ import (
    TITULO_APP,    GEOMETRIA_APP,
    SPLITTER_PRINCIPAL,    SPLITTER_COL1,
    SPLITTER_COL2,    COR_MENU_BG,    COR_MENU_TEXTO,
    COR_MENU_HOVER_BG,    COR_MENU_HOVER_TEXTO,
    COR_MENU_ITEM,    COR_MENU_ITEM_HOVER,
    COR_TOOLBAR_TERM_BG,    COR_BTN_RUN_BG,
    COR_BTN_RUN_HOVER,    ATALHO_NOVO_PROJETO,
    ATALHO_ABRIR_PROJETO,    ATALHO_ABRIR_ARQUIVO,
    ATALHO_SALVAR,    ATALHO_EXECUTAR,
    ATALHO_TAREFAS_PROJETO,    ATALHO_TAREFAS_GLOBAIS,
    ATALHO_EDITAR_TEMA,    ATALHO_EDITAR_ATALHOS,
    ATALHO_EDITOR_CONFIG,    ATALHO_AUTOCOMPLETE,
    PASTA_PROJETOS,    PASTA_APPDATA,
    ARQUIVO_CONFIG,    ARQUIVO_ATALHOS,    ARQUIVO_TEMA,
    COR_SUCESSO,    COR_INFO,    COR_AVISO,    COR_CINZA_TEXTO,
    BORDA_CONTORNO_UI)

from ..barra_aba_topo import BarraTitulo
from ..barra_lateral_direita import BarraLateralDireita


class _CriadorVenv(_ThreadSegura):
    """Cria a .venv do novo projeto em background, sem bloquear a UI."""

    concluido = Signal(str)

    erro = Signal(str)

    progresso = Signal(str)  # etapa atual para exibir na status bar

    def __init__(self, caminho: str, python_exe: str = ""):
        super().__init__()

        self._caminho = caminho

        self._python_exe = python_exe
        ensure_task(self, "VENV")

    def run(self):
        _task = ensure_task(self, "VENV")
        event("RUN_ENTER", "VENV", _task, obj=self)
        try:
            self.progresso.emit(

                f"python -m venv {os.path.basename(self._caminho)}\\.venv"

            )

            from COMPARTILHADO_.processos.venv_projeto import criar_venv_projeto
            python_venv = criar_venv_projeto(
                self._caminho,
                self._python_exe,
            )
            self.progresso.emit(f"Virtualenv pronta: {python_venv}")

            self.concluido.emit(self._caminho)
            event("RESULT_EMITTED", "VENV", _task, obj=self, success=True)

        except Exception as e:
            self.erro.emit(str(e))
            event("ERROR", "VENV", _task, obj=self, error=str(e))
        finally:
            event("RUN_EXIT", "VENV", _task, obj=self)

class _AnalisadorProjeto(_ThreadSegura):
    """Varre o projeto em background e retorna estatísticas para a statusbar."""

    concluido = Signal(dict)

    def __init__(self, caminho: str):
        super().__init__()

        self._caminho = caminho
        ensure_task(self, "ANALISE")

    def run(self):
        _task = ensure_task(self, "ANALISE")
        event("RUN_ENTER", "ANALISE", _task, obj=self)
        try:
            from collections import defaultdict
            from pathlib import Path
            _excluidos = {

                ".hen",

                "venv",

                ".venv",

                "env",

                ".git",

                "__pycache__",

                ".idea",

                ".nox",

                ".tox",

                "__pypackages__",

            }

            caminho = Path(self._caminho)

            total_pastas = 0

            total_arquivos = 0

            por_extensao = defaultdict(int)

            for root, dirs, files in os.walk(caminho):
                if self.isInterruptionRequested():
                    break
                dirs[:] = [d for d in dirs if d not in _excluidos]

                total_pastas += len(dirs)

                for f in files:
                    if self.isInterruptionRequested():
                        break
                    total_arquivos += 1

                    ext = Path(f).suffix.lower() or "SEM"

                    por_extensao[ext] += 1

                    #print()

            self.concluido.emit(

                {

                    "pastas": total_pastas,

                    "arquivos": total_arquivos,

                    "extensao": dict(por_extensao),

                }

            )
            event("RESULT_EMITTED", "ANALISE", _task, obj=self,
                  total_files=total_arquivos, total_dirs=total_pastas)
        except Exception as e:
            from LOG_.log import log
            log.erro("workers.py", "_AnalisadorProjeto.run", "excecao nao tratada na thread", str(e))
            self.concluido.emit({})
            event("ERROR", "ANALISE", _task, obj=self, error=str(e))
        finally:
            event("RUN_EXIT", "ANALISE", _task, obj=self)

def _recarregar_se_necessario(explorer, caminho: str) -> None:
    """Recarrega o explorer se o arquivo foi modificado desde o último load.

    Evita recarregar quando o explorer salvou o arquivo (flag _salvando já

    cuida disso no watcher), mas garante sync ao refocalizar uma aba JSON

    cujo arquivo foi editado enquanto outro tab estava ativo.

    """

    import os
    try:
        mtime_disco = os.path.getmtime(caminho)

    except OSError:
        return

    mtime_explorer = getattr(explorer, "_ultimo_mtime", 0.0)

    if mtime_disco > mtime_explorer + 0.5:
        explorer._carregar()

def _garantir_hen_no_gitignore(caminho_projeto: str) -> None:
    """Garante que .hen/ está no .gitignore do projeto sem sobrescrever regras existentes."""
    gitignore = os.path.join(caminho_projeto, ".gitignore")
    try:
        conteudo = open(gitignore, encoding="utf-8").read() if os.path.isfile(gitignore) else ""
        linhas = {l.strip() for l in conteudo.splitlines()}
        if ".hen/" not in linhas and ".hen" not in linhas:
            with open(gitignore, "a", encoding="utf-8") as f:
                if conteudo and not conteudo.endswith("\n"):
                    f.write("\n")
                f.write(".hen/\n")
    except Exception:
        pass
