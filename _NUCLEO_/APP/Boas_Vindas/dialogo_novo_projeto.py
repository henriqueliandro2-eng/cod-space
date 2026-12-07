# 📁 _NUCLEO_.APP/dialogo_novo_projeto.py
"""
Componentes do fluxo de criação e dos templates de novos projetos da hen IDE.
"""

import os
import subprocess
import sys
import time
import uuid
from PySide6.QtCore import Qt, QObject, QThread, Signal, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton,
    QFrame, QScrollArea, QMessageBox, QProgressBar, QComboBox,
    QTextEdit, QDialog, QDialogButtonBox, QPlainTextEdit, QTreeWidget,
    QTreeWidgetItem, QInputDialog,
)

from CONFIGURA_ import (
    CINZA_ESCURO,
    BRANCO,
    VERDE,
    VERDE_AZULADO,
    VERDE_PETROLEO,
    COR_CINZA_TEXTO,
    COR_SUCESSO,
    COR_SEPARADOR,
    FONTE_UI,
    FONTE_UI_FALLBACK,
    TAMANHO_FONTE_UI,
    BORDA_GERAL,
    PRETO_FOSCO,
)
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.gerenciador_templates import (
    carregar as _carregar_templates,
    salvar as _salvar_templates,
)
from COMPARTILHADO_.projeto_arquivos import (
    criar_arquivos_projeto,
    nome_diretorio_valido,
    salvar_metadados_projeto,
    sugerir_nome_diretorio,
)
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from COMPARTILHADO_.THREAD.diagnostico_workers import ensure_task, event
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from .modelo_templates import ArvoreTemplates, aplicar_edicao_modal

# ── helper de log ─────────────────────────────────────────────────────────────
def _log(funcao: str, msg: str) -> None:
    try:
        from LOG_.log import log as _l
        _l.info("dialogo_novo_projeto.py", funcao, msg)
    except Exception:
        pass


def _tema_cor(chave: str, fallback: str) -> str:
    """Lê uma cor do mesmo tema usado pela JanelaPicker."""
    try:
        return tema_global().cor(chave, fallback)
    except Exception:
        return fallback


# ──────────────────────────────────────────────────────────────────────────────
# Thread: cria a .venv
# ──────────────────────────────────────────────────────────────────────────────

class _CriadorVenv(_ThreadSegura):
    concluido = Signal(str)
    erro      = Signal(str)
    progresso = Signal(str)

    def __init__(self, caminho: str, python_exe: str):
        super().__init__()
        self._caminho    = caminho
        self._python_exe = python_exe
        ensure_task(self, "VENV")
        event(
            "TARGET_BOUND",
            "VENV",
            getattr(self, "_hen_diag_task", ""),
            obj=self,
            destination=self._caminho,
            python_executable=self._python_exe,
        )

    def run(self):
        _task = ensure_task(self, "VENV")
        event("RUN_ENTER", "VENV", _task, obj=self)
        _log("_CriadorVenv.run", f"iniciando — python={self._python_exe} caminho={self._caminho}")
        try:
            venv_path = os.path.join(self._caminho, ".venv")
            self.progresso.emit(
                f"python -m venv {os.path.basename(self._caminho)}\\.venv"
            )
            proc = subprocess.Popen(
                [self._python_exe, "-m", "venv", venv_path],
                **opcoes_processo_sem_console(),
            )
            self.progresso.emit(
                "Aguardando o Python concluir a criação do ambiente..."
            )
            _log("_CriadorVenv.run", "Popen lançado — aguardando proc.wait(timeout=120)")
            try:
                proc.wait(timeout=120)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                _log("_CriadorVenv.run", "TIMEOUT — processo morto")
                self.erro.emit("Criação do .venv demorou demais (>2 min).")
                return
            _log("_CriadorVenv.run", f"concluído — returncode={proc.returncode}")
            if proc.returncode == 0:
                self.concluido.emit(self._caminho)
                event("RESULT_EMITTED", "VENV", _task, obj=self, success=True)
            else:
                self.erro.emit(f"python -m venv falhou (código {proc.returncode}).")
                event("RESULT_EMITTED", "VENV", _task, obj=self, success=False,
                      returncode=proc.returncode)
        except Exception as e:
            _log("_CriadorVenv.run", f"EXCEÇÃO: {e}")
            self.erro.emit(str(e))
            event("ERROR", "VENV", _task, obj=self, error=str(e))
        finally:
            event("RUN_EXIT", "VENV", _task, obj=self)

# ──────────────────────────────────────────────────────────────────────────────
# Thread: busca Pythons no sistema
# ──────────────────────────────────────────────────────────────────────────────

class _BuscadorPython(_ThreadSegura):
    """
    Busca interpretadores Python instalados em background.

    Usa _ThreadSegura (QThread dedicado) em vez de QRunnable/QThreadPool.
    Motivo: o QThreadPool reutiliza threads entre runnables. Se outro runnable
    (ex: código Git) inicializou COM como STA naquele thread, o próximo
    runnable recebe o thread já em STA — CoInitializeEx(MTA) retorna
    0x8001010d e proc.wait() explode. Thread dedicada garante COM limpo.
    COM é inicializado automaticamente por _ThreadSegura.__init_subclass__.
    """
    encontrado = Signal(str, str)   # (exe, versao)
    concluido  = Signal()

    _LOCAIS_WIN = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python"),
        os.path.expandvars(r"%APPDATA%\Python"),
        r"C:\Python",
        r"C:\Program Files\Python",
        r"C:\Program Files (x86)\Python",
    ]

    def __init__(self):
        super().__init__()
        self._hen_diag_result_count = 0
        self._hen_diag_candidate_count = 0
        ensure_task(self, "PYTHON_SEARCH")
        event(
            "TARGET_BOUND",
            "PYTHON_SEARCH",
            getattr(self, "_hen_diag_task", ""),
            obj=self,
            search_scope="PATH,py --list-paths,known Windows locations",
            ide_python=sys.executable,
        )

    def _aguardar_processo(self, proc, timeout_seconds: float) -> bool:
        """Aguarda em fatias curtas para poder cancelar busca e subprocesso."""
        limite = time.monotonic() + timeout_seconds
        while True:
            if self.isInterruptionRequested():
                break
            restante = limite - time.monotonic()
            if restante <= 0:
                break
            try:
                proc.wait(timeout=min(0.05, restante))
                return True
            except subprocess.TimeoutExpired:
                continue

        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        return False

    def _localizar_executavel(self, nome: str) -> str:
        """Localiza um executável sem chamar shutil.which no Windows.

        Em algumas instalações do Windows, ``shutil.which`` pode acionar
        uma consulta de shell/COM e retornar 0x8001010d quando executada no
        worker. A busca manual só consulta o PATH e o sistema de arquivos.
        """
        caminhos = os.environ.get("PATH", "").split(os.pathsep)
        extensoes = [""]
        if sys.platform == "win32":
            extensoes = [
                ext for ext in os.environ.get("PATHEXT", ".EXE;.BAT;.CMD").split(";")
                if ext
            ]
        for pasta in caminhos:
            if self.isInterruptionRequested():
                return ""
            pasta = pasta.strip().strip('"')
            if not pasta:
                continue
            for ext in extensoes:
                if self.isInterruptionRequested():
                    return ""
                candidato = os.path.join(pasta, nome + ext)
                event(
                    "PATH_CANDIDATE",
                    "PYTHON_SEARCH",
                    getattr(self, "_hen_diag_task", ""),
                    obj=self,
                    executable_name=nome,
                    candidate=candidato,
                )
                try:
                    if os.path.isfile(candidato):
                        event(
                            "PATH_MATCH",
                            "PYTHON_SEARCH",
                            getattr(self, "_hen_diag_task", ""),
                            obj=self,
                            executable_name=nome,
                            candidate=candidato,
                        )
                        return candidato
                except OSError:
                    event(
                        "PATH_STAT_ERROR",
                        "PYTHON_SEARCH",
                        getattr(self, "_hen_diag_task", ""),
                        obj=self,
                        executable_name=nome,
                        candidate=candidato,
                    )
                    continue
        return ""

    def run(self):
        _task = ensure_task(self, "PYTHON_SEARCH")
        event(
            "RUN_ENTER",
            "PYTHON_SEARCH",
            _task,
            obj=self,
            search_scope="PATH,py --list-paths,known Windows locations",
        )
        _log("_BuscadorPython.run", "thread iniciada — COM auto-inicializado por _ThreadSegura")
        try:
            self._run_impl()
        except Exception as exc:
            _log("_BuscadorPython.run", f"ERRO inesperado: {exc}")
            event("ERROR", "PYTHON_SEARCH", _task, obj=self, error=str(exc))
        finally:
            event(
                "RESULT_EMITTED",
                "PYTHON_SEARCH",
                _task,
                obj=self,
                result_count=self._hen_diag_result_count,
                candidate_count=self._hen_diag_candidate_count,
            )
            event(
                "RUN_EXIT",
                "PYTHON_SEARCH",
                _task,
                obj=self,
                result_count=self._hen_diag_result_count,
                candidate_count=self._hen_diag_candidate_count,
            )
            _log("_BuscadorPython.run", "thread concluída")
            self.concluido.emit()

    def _run_impl(self):
        # Reutiliza a task criada e associada no __init__. O escopo local é
        # necessário porque _emitir() fecha sobre esta variável.
        _task = getattr(self, "_hen_diag_task", "") or ensure_task(
            self, "PYTHON_SEARCH"
        )
        vistos = set()
        ide_python = os.path.normcase(os.path.abspath(sys.executable))

        def _emitir(exe):
            if self.isInterruptionRequested():
                return
            exe = os.path.normcase(os.path.abspath(exe))
            self._hen_diag_candidate_count += 1
            if exe in vistos:
                event(
                    "CANDIDATE_SKIPPED",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    reason="duplicate",
                )
                return
            if not os.path.isfile(exe):
                event(
                    "CANDIDATE_SKIPPED",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    reason="not_a_file",
                )
                return
            # A venv da IDE (venv 1) nunca pode ser oferecida para criar a
            # venv do projeto (venv 2). O filtro fica no worker para cobrir
            # PATH, launcher py e varredura de diretórios.
            if exe == ide_python:
                _log("_BuscadorPython._emitir", f"ignorado (Python da IDE): {exe}")
                event(
                    "CANDIDATE_SKIPPED",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    reason="ide_python",
                )
                return
            # Stub da Microsoft Store — dispara COM/STA (0x8001010d) em proc.wait()
            if "windowsapps" in exe:
                _log("_BuscadorPython._emitir", f"ignorado (WindowsApps stub): {exe}")
                event(
                    "CANDIDATE_SKIPPED",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    reason="windowsapps_stub",
                )
                return
            vistos.add(exe)
            event(
                "CANDIDATE_TEST_BEGIN",
                "PYTHON_SEARCH",
                _task,
                obj=self,
                candidate=exe,
            )
            _log("_BuscadorPython._emitir", f"testando: {exe}")
            versao = self._versao(exe)
            if self.isInterruptionRequested():
                return
            if versao:
                self._hen_diag_result_count += 1
                _log("_BuscadorPython._emitir", f"OK → Python {versao} — {exe}")
                self.encontrado.emit(exe, versao)
                event(
                    "RESULT_EMITTED",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    version=versao,
                    result_count=self._hen_diag_result_count,
                )
                event(
                    "CANDIDATE_TEST_END",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    accepted=True,
                    version=versao,
                )
            else:
                _log("_BuscadorPython._emitir", f"sem versão válida: {exe}")
                event(
                    "CANDIDATE_TEST_END",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    candidate=exe,
                    accepted=False,
                )

        for nome in ("python", "python3", "python3.13", "python3.12",
                     "python3.11", "python3.10", "python3.9"):
            if self.isInterruptionRequested():
                return
            found = self._localizar_executavel(nome)
            if found:
                _emitir(found)

        if sys.platform == "win32":
            try:
                if self.isInterruptionRequested():
                    return
                py = self._localizar_executavel("py")
                if py:
                    _saida_path = os.path.join(
                        os.path.abspath(os.environ.get("TEMP", ".")),
                        f"hen_py_list_{uuid.uuid4().hex}.txt",
                    )
                    try:
                        event(
                            "SUBPROCESS_START",
                            "PYTHON_SEARCH",
                            _task,
                            obj=self,
                            executable=py,
                            arguments=["--list-paths"],
                            output_file=_saida_path,
                        )
                        with open(_saida_path, "wb") as _f:
                            proc = subprocess.Popen(
                                [py, "--list-paths"],
                                **opcoes_processo_sem_console(
                                    stdout=_f,
                                    stderr=subprocess.DEVNULL,
                                ),
                            )
                        _log("_BuscadorPython._run_impl", "aguardando py --list-paths")
                        concluido = self._aguardar_processo(proc, timeout_seconds=5)
                        if concluido:
                            event(
                                "SUBPROCESS_RETURN",
                                "PYTHON_SEARCH",
                                _task,
                                obj=self,
                                executable=py,
                                arguments=["--list-paths"],
                                returncode=proc.returncode,
                            )
                        elif self.isInterruptionRequested():
                            event(
                                "INTERRUPTED",
                                "PYTHON_SEARCH",
                                _task,
                                obj=self,
                                executable=py,
                                arguments=["--list-paths"],
                            )
                            return
                        else:
                            event(
                                "SUBPROCESS_TIMEOUT",
                                "PYTHON_SEARCH",
                                _task,
                                obj=self,
                                executable=py,
                                arguments=["--list-paths"],
                                timeout_seconds=5,
                            )
                            _log("_BuscadorPython._run_impl", "py --list-paths timeout — kill")
                        with open(_saida_path, "rb") as _f:
                            out = _f.read().decode(errors="ignore")
                    finally:
                        try:
                            os.unlink(_saida_path)
                        except OSError:
                            pass
                    for linha in out.splitlines():
                        if self.isInterruptionRequested():
                            return
                        for parte in linha.strip().split():
                            if self.isInterruptionRequested():
                                return
                            if parte.lower().endswith("python.exe"):
                                _emitir(parte)
            except Exception as exc:
                _log("_BuscadorPython._run_impl", f"ERRO em py --list-paths: {exc}")
                event(
                    "SUBPROCESS_ERROR",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    executable=locals().get("py", ""),
                    arguments=["--list-paths"],
                    error=str(exc),
                )

            for raiz in self._LOCAIS_WIN:
                if self.isInterruptionRequested():
                    return
                if not os.path.isdir(raiz):
                    continue
                with os.scandir(raiz) as entradas:
                    for entrada in entradas:
                        if self.isInterruptionRequested():
                            return
                        if not entrada.is_dir():
                            continue
                        for sub in ("Scripts", ""):
                            if self.isInterruptionRequested():
                                return
                            _emitir(os.path.join(entrada.path, sub, "python.exe"))
        else:
            for prefixo in ("/usr", "/usr/local",
                            os.path.expanduser("~/.local"),
                            "/opt/homebrew", "/opt/local"):
                if self.isInterruptionRequested():
                    return
                for nome in ("python3", "python"):
                    if self.isInterruptionRequested():
                        return
                    _emitir(os.path.join(prefixo, "bin", nome))

    def _versao(self, exe: str) -> str:
        """Versão do interpretador via proc.wait() — sem sleep, sem threads internas."""
        if self.isInterruptionRequested():
            return ""
        _task = getattr(self, "_hen_diag_task", "")
        _saida_path = os.path.join(
            os.path.abspath(os.environ.get("TEMP", ".")),
            f"hen_py_version_{uuid.uuid4().hex}.txt",
        )
        try:
            event(
                "SUBPROCESS_START",
                "PYTHON_SEARCH",
                _task,
                obj=self,
                executable=exe,
                arguments=["--version"],
                output_file=_saida_path,
            )
            with open(_saida_path, "wb") as _f:
                proc = subprocess.Popen(
                    [exe, "--version"],
                    **opcoes_processo_sem_console(
                        stdout=_f,
                        stderr=subprocess.DEVNULL,
                    ),
                )
            concluido = self._aguardar_processo(proc, timeout_seconds=3)
            if concluido:
                event(
                    "SUBPROCESS_RETURN",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    executable=exe,
                    arguments=["--version"],
                    returncode=proc.returncode,
                )
            elif self.isInterruptionRequested():
                event(
                    "INTERRUPTED",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    executable=exe,
                    arguments=["--version"],
                )
                return ""
            else:
                event(
                    "SUBPROCESS_TIMEOUT",
                    "PYTHON_SEARCH",
                    _task,
                    obj=self,
                    executable=exe,
                    arguments=["--version"],
                    timeout_seconds=3,
                )
                return ""
            with open(_saida_path, "rb") as _f:
                out = _f.read().decode(errors="ignore").strip()
            return out.split()[-1] if out.startswith("Python") else ""
        except Exception as exc:
            event(
                "SUBPROCESS_ERROR",
                "PYTHON_SEARCH",
                _task,
                obj=self,
                executable=exe,
                arguments=["--version"],
                error=str(exc),
            )
            return ""
        finally:
            try:
                os.unlink(_saida_path)
            except OSError:
                pass

# ──────────────────────────────────────────────────────────────────────────────
# Thread: git clone (movida de painel_boas_vindas para poder ser importada
# diretamente por janela_picker.py sem depender do módulo que será removido)
# ──────────────────────────────────────────────────────────────────────────────

class _WorkerClone(QObject):
    """Executa git clone em thread separada para não travar a UI."""
    concluido = Signal(bool, str)   # (sucesso, mensagem_erro)
    progresso = Signal(str)         # mensagens intermediárias

    def __init__(self, url: str, destino: str, token: str = ""):
        super().__init__()
        self._url     = url
        self._destino = destino
        self._token   = token or ""
        _task = ensure_task(self, "CLONE")
        event(
            "TARGET_BOUND",
            "CLONE",
            _task,
            obj=self,
            source_url=self._url,
            destination=self._destino,
        )

    def run(self):
        _task = ensure_task(self, "CLONE")
        event("RUN_ENTER", "CLONE", _task, obj=self)
        try:
            from _MOTORES_.GITS.git_gerente import GerenciadorGit
            resultado = GerenciadorGit().baixar_projeto(
                self._url,
                self._destino,
                self._token,
            )
            self.concluido.emit(
                resultado.ok,
                "" if resultado.ok else (resultado.erro or "Erro desconhecido."),
            )
            event("RESULT_EMITTED", "CLONE", _task, obj=self,
                  success=bool(resultado.ok))
        except Exception as e:
            self.concluido.emit(False, str(e))
            event("ERROR", "CLONE", _task, obj=self, error=str(e))
        finally:
            event("RUN_EXIT", "CLONE", _task, obj=self)


# ──────────────────────────────────────────────────────────────────────────────
# Widget de uma linha de template
# ──────────────────────────────────────────────────────────────────────────────

class _LinhaTemplate(QWidget):
    """
    Uma linha expansível de template de arquivo.
    Linha compacta com nome + extensão + botão remover.
    Clica em "▼ conteúdo" para expandir e editar o conteúdo inicial.
    """
    removido = Signal(object)

    _EXTENSOES = [".py", ".json", ".md", ".txt", ".html", ".css",
                  ".js", ".ts", ".yaml", ".toml", ".sql", ".sh",
                  ".bat", ".xml", ".csv", "(sem extensão)"]

    # ⚠️  função grande (77 linhas)
    # 💡 ext_opc = Literal[".py"] ← defina os valores válidos
    def __init__(self, nome: str = "", ext: str = ".py", conteudo: str = "", parent=None):
        super().__init__(parent)
        self._expandido = False

        lay_externo = QVBoxLayout(self)
        lay_externo.setContentsMargins(0, 2, 0, 2)
        lay_externo.setSpacing(2)

        # ── Linha superior: nome | ext | ▼ | ✕ ──────────────────────────────
        linha_topo = QWidget()
        lay_topo = QHBoxLayout(linha_topo)
        lay_topo.setContentsMargins(0, 0, 0, 0)
        lay_topo.setSpacing(6)

        self._campo = QLineEdit()
        self._campo.setPlaceholderText("nome do arquivo")
        self._campo.setFixedHeight(28)
        if nome:
            self._campo.setText(nome)

        self._combo = QComboBox()
        self._combo.setFixedHeight(28)
        self._combo.setFixedWidth(110)
        for e in self._EXTENSOES:
            self._combo.addItem(e)
        opcao_extensao = "(sem extensão)" if ext == "" else ext
        if opcao_extensao in self._EXTENSOES:
            self._combo.setCurrentText(opcao_extensao)
        # Atualiza placeholder do conteúdo quando a extensão muda
        self._combo.currentTextChanged.connect(self._ao_mudar_extensao)

        self._btn_expandir = QPushButton("▼ conteúdo")
        self._btn_expandir.setFixedHeight(24)
        self._btn_expandir.setCursor(Qt.PointingHandCursor)
        self._btn_expandir.setToolTip("Editar conteúdo inicial do arquivo")
        self._btn_expandir.setStyleSheet(
            f"QPushButton {{ color: {_tema_cor('interface.texto_fraco', '#7094A1')};"
            " background: transparent; border: none; font-size: 10px; }"
            f"QPushButton:hover {{ color: {_tema_cor('interface.texto_destaque', '#4ec994')};"
            " text-decoration: underline; }"
        )
        self._btn_expandir.clicked.connect(self._toggle_conteudo)

        btn_rem = QPushButton("✕")
        btn_rem.setFixedSize(24, 24)
        btn_rem.setCursor(Qt.PointingHandCursor)
        btn_rem.setToolTip("Remover este arquivo do template")
        btn_rem.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            f"QPushButton:hover {{ color: {_tema_cor('log.erro', '#e06c75')}; }}"
        )
        btn_rem.clicked.connect(lambda: self.removido.emit(self))

        lay_topo.addWidget(self._campo, 1)
        lay_topo.addWidget(self._combo)
        lay_topo.addWidget(self._btn_expandir)
        lay_topo.addWidget(btn_rem)
        lay_externo.addWidget(linha_topo)

        # ── Área de conteúdo (oculta por padrão) ─────────────────────────────
        self._area_conteudo = QWidget()
        lay_conteudo = QVBoxLayout(self._area_conteudo)
        lay_conteudo.setContentsMargins(0, 0, 0, 4)
        lay_conteudo.setSpacing(2)

        lbl = QLabel("Conteúdo inicial do arquivo:")
        lbl.setStyleSheet(
            f"font-size: 10px; color: {_tema_cor('interface.texto_fraco', '#7094A1')};"
        )
        lay_conteudo.addWidget(lbl)

        self._editor = QTextEdit()
        self._editor.setFixedHeight(120)
        self._editor.setPlaceholderText(self._placeholder_para_ext(ext))
        self._editor.setLineWrapMode(QTextEdit.NoWrap)
        self._editor.setStyleSheet(
            f"QTextEdit {{ background: {_tema_cor('interface.inputs', '#082C3A')};"
            f" color: {_tema_cor('interface.texto', '#EDEEF0')};"
            f" border: 1px solid {_tema_cor('interface.borda', 'transparent')};"
            " font-family: monospace; font-size: 11px; }"
        )
        if conteudo:
            self._editor.setPlainText(conteudo)
        lay_conteudo.addWidget(self._editor)

        self._area_conteudo.setVisible(False)
        lay_externo.addWidget(self._area_conteudo)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _placeholder_para_ext(self, ext: str) -> str:
        placeholders = {
            ".py":   "# código Python inicial...\n\ndef main():\n    pass",
            ".json": '{\n  "chave": "valor"\n}',
            ".md":   "# Título\n\nDescrição do projeto...",
            ".html": "<!DOCTYPE html>\n<html>\n<body>\n</body>\n</html>",
            ".yaml": "chave: valor",
            ".toml": '[projeto]\nnome = "meu_projeto"',
            ".sh":   "#!/bin/bash\nset -e",
            ".bat":  "@echo off",
        }

        return placeholders.get(ext, "Conteúdo inicial do arquivo...")

    def _ao_mudar_extensao(self, ext: str):
        self._editor.setPlaceholderText(self._placeholder_para_ext(ext))

    def _toggle_conteudo(self):
        self._expandido = not self._expandido
        self._area_conteudo.setVisible(self._expandido)
        self._btn_expandir.setText("▲ conteúdo" if self._expandido else "▼ conteúdo")

    # ── dado público ──────────────────────────────────────────────────────────

    def dados(self) -> dict:
        nome = self._campo.text().strip()
        ext  = self._combo.currentText()
        if ext == "(sem extensão)":
            ext = ""
        conteudo = self._editor.toPlainText()

        return {"tipo": "arquivo", "nome": nome, "ext": ext, "conteudo": conteudo}

# ──────────────────────────────────────────────────────────────────────────────
# Widget de pasta (agrupa arquivos filhos)
# ──────────────────────────────────────────────────────────────────────────────

class _LinhaPasta(QWidget):
    """
    Uma entrada de pasta no template.
    Mostra nome da pasta + lista expansível de arquivos filhos.
    """
    removido = Signal(object)

    def __init__(self, nome: str = "", filhos: list | None = None, parent=None):
        super().__init__(parent)
        self._expandido = True
        self._filhos: list[QWidget] = []

        lay_externo = QVBoxLayout(self)
        lay_externo.setContentsMargins(0, 4, 0, 4)
        lay_externo.setSpacing(2)

        # ── Cabeçalho da pasta ────────────────────────────────────────────────
        linha_topo = QWidget()
        lay_topo = QHBoxLayout(linha_topo)
        lay_topo.setContentsMargins(0, 0, 0, 0)
        lay_topo.setSpacing(6)

        lbl_icone = QLabel("📁")
        lbl_icone.setFixedWidth(20)
        lbl_icone.setStyleSheet("background: transparent;")
        lay_topo.addWidget(lbl_icone)

        self._campo = QLineEdit()
        self._campo.setPlaceholderText("nome da pasta")
        self._campo.setFixedHeight(28)
        if nome:
            self._campo.setText(nome)

        self._btn_expandir = QPushButton("▲ arquivos")
        self._btn_expandir.setFixedHeight(24)
        self._btn_expandir.setCursor(Qt.PointingHandCursor)
        self._btn_expandir.setToolTip("Mostrar/ocultar arquivos desta pasta")
        self._btn_expandir.setStyleSheet(
            f"QPushButton {{ color: {_tema_cor('interface.texto_fraco', '#7094A1')};"
            " background: transparent; border: none; font-size: 10px; }"
            f"QPushButton:hover {{ color: {_tema_cor('interface.texto_destaque', '#4ec994')};"
            " text-decoration: underline; }"
        )
        self._btn_expandir.clicked.connect(self._toggle)

        btn_rem = QPushButton("✕")
        btn_rem.setFixedSize(24, 24)
        btn_rem.setCursor(Qt.PointingHandCursor)
        btn_rem.setToolTip("Remover esta pasta do template")
        btn_rem.setStyleSheet(
            "QPushButton { background: transparent; border: none; }"
            f"QPushButton:hover {{ color: {_tema_cor('log.erro', '#e06c75')}; }}"
        )
        btn_rem.clicked.connect(lambda: self.removido.emit(self))

        lay_topo.addWidget(self._campo, 1)
        lay_topo.addWidget(self._btn_expandir)
        lay_topo.addWidget(btn_rem)
        lay_externo.addWidget(linha_topo)

        # ── Área interior (arquivos filhos) ───────────────────────────────────
        self._area_filhos = QWidget()
        self._lay_filhos = QVBoxLayout(self._area_filhos)
        self._lay_filhos.setContentsMargins(24, 4, 0, 4)
        self._lay_filhos.setSpacing(2)

        self._controles_filhos = QWidget()
        lay_controles = QHBoxLayout(self._controles_filhos)
        lay_controles.setContentsMargins(0, 0, 0, 0)
        lay_controles.setSpacing(4)

        estilo_add = (
            f"QPushButton {{ color: {_tema_cor('interface.texto_fraco', '#7094A1')};"
            f" background: transparent; border: 1px dashed "
            f"{_tema_cor('interface.borda', '#3a4a3a')};"
            " border-radius: 3px; font-size: 10px; }"
            f"QPushButton:hover {{ border-color: {_tema_cor('interface.texto_destaque', '#4ec994')};"
            f" color: {_tema_cor('interface.texto_destaque', '#4ec994')}; }}"
        )

        self._btn_add_filho = QPushButton("＋  arquivo")
        self._btn_add_filho.setCursor(Qt.PointingHandCursor)
        self._btn_add_filho.setFixedHeight(24)
        self._btn_add_filho.setStyleSheet(estilo_add)
        self._btn_add_filho.clicked.connect(
            lambda _=False: self._adicionar_filho()
        )
        lay_controles.addWidget(self._btn_add_filho)

        self._btn_add_pasta = QPushButton("📁  pasta")
        self._btn_add_pasta.setCursor(Qt.PointingHandCursor)
        self._btn_add_pasta.setFixedHeight(24)
        self._btn_add_pasta.setStyleSheet(estilo_add)
        self._btn_add_pasta.clicked.connect(
            lambda _=False: self._adicionar_subpasta()
        )
        lay_controles.addWidget(self._btn_add_pasta)
        self._lay_filhos.addWidget(self._controles_filhos)

        lay_externo.addWidget(self._area_filhos)

        # Carrega filhos iniciais
        if filhos:
            for filho in filhos:
                self._adicionar_item(filho)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _toggle(self):
        self._expandido = not self._expandido
        self._area_filhos.setVisible(self._expandido)
        self._btn_expandir.setText("▲ arquivos" if self._expandido else "▼ arquivos")

    def _adicionar_filho(self, nome: str = "", ext: str = ".py", conteudo: str = ""):
        self._adicionar_item({
            "tipo": "arquivo",
            "nome": nome,
            "ext": ext,
            "conteudo": conteudo,
        })

    def _adicionar_subpasta(self, nome: str = "", filhos: list | None = None):
        self._adicionar_item({
            "tipo": "pasta",
            "nome": nome,
            "filhos": filhos or [],
        })

    def _adicionar_item(self, item: dict):
        if item.get("tipo") == "pasta":
            filho = _LinhaPasta(
                item.get("nome", ""),
                item.get("filhos", []),
                self,
            )
        else:
            filho = _LinhaTemplate(
                item.get("nome", ""),
                item.get("ext", ".py"),
                item.get("conteudo", ""),
                self,
            )
        filho.removido.connect(self._remover_filho)
        self._filhos.append(filho)
        idx = self._lay_filhos.indexOf(self._controles_filhos)
        self._lay_filhos.insertWidget(idx, filho)

    def _remover_filho(self, filho: _LinhaTemplate):
        if filho in self._filhos:
            self._filhos.remove(filho)
        self._lay_filhos.removeWidget(filho)
        filho.deleteLater()

    # ── dado público ──────────────────────────────────────────────────────────

    def dados(self) -> dict:
        nome = self._campo.text().strip()
        filhos = []
        for filho in self._filhos:
            dados = filho.dados()
            if dados["nome"]:
                filhos.append(dados)
        return {"tipo": "pasta", "nome": nome, "filhos": filhos}

# ──────────────────────────────────────────────────────────────────────────────
# Painel principal
# ──────────────────────────────────────────────────────────────────────────────

class _PainelNovoProjetoLegado(QWidget):
    criar_projeto = Signal(str, str, str)   # nome_diretorio, destino, python_exe
    voltar        = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._python_selecionado: str = ""
        self._exigir_python = True
        self._nome_diretorio_personalizado = False
        self._linhas_template: list[_LinhaTemplate] = []
        self._montar_ui()
        self._carregar_templates()

    def _cor(self, chave: str, fallback: str) -> str:
        return tema_global().cor(chave, fallback)

    def _sugerir_diretorio_pelo_nome(self, nome: str) -> None:
        if self._nome_diretorio_personalizado:
            return
        self._campo_diretorio.setText(sugerir_nome_diretorio(nome))

    def _ao_editar_nome_diretorio(self, nome: str) -> None:
        self._nome_diretorio_personalizado = bool(nome.strip())
        if not self._nome_diretorio_personalizado:
            self._sugerir_diretorio_pelo_nome(self._campo_nome_projeto.text())

    def definir_config(
        self,
        pasta_destino: str,
        python_exe: str,
        python_versao: str = "",
    ) -> None:
        """Recebe a configuração escolhida na coluna de configuração do picker.

        O picker é a fonte dessa configuração; o painel de criação apenas
        recebe os valores e não deve pedir novamente uma pasta ou interpretador.
        A segunda tela apenas exibe um resumo dessas escolhas.
        Quando ``python_exe`` está vazio, a criação é deliberadamente manual e
        não pode ser bloqueada pela validação do interpretador.
        """
        self._campo_destino.setText(pasta_destino or "—")
        self._python_selecionado = (python_exe or "").strip()
        self._python_versao = (python_versao or "").strip()
        self._exigir_python = bool(self._python_selecionado)

        if self._python_selecionado:
            nome_python = (
                f"Python {self._python_versao}"
                if self._python_versao
                else "Interpretador Python selecionado"
            )
            self._label_config_python_nome.setText(nome_python)
            self._label_config_python_path.setText(self._python_selecionado)
            self._label_config_python_path.setVisible(True)
        else:
            self._label_config_python_nome.setText("Criação automática desativada")
            self._label_config_python_path.setText(
                "A .venv poderá ser configurada manualmente depois."
            )
            self._label_config_python_path.setVisible(True)

    # ── UI ───────────────────────────────────────────────────────────────────

    # ⚠️  função grande (204 linhas)
    def _montar_ui(self):
        self._init_cores()
        self.setStyleSheet(
            f"""
            QWidget {{
                background: {self._cf};
                color: {self._ctx};
                font-family: "{FONTE_UI}", "{FONTE_UI_FALLBACK}";
                font-size: {TAMANHO_FONTE_UI};
            }}
            QLineEdit, QComboBox, QTextEdit {{
                background: {self._cinput};
                color: {self._ctx};
                border: 1px solid {self._cbd};
                border-radius: 4px;
            }}
            QPushButton {{
                color: {self._ctx};
                background: {self._cbutton};
                border: 1px solid {self._cbd};
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background: {self._chv};
                color: {self._cvd};
            }}
            QScrollArea {{
                background: {self._cf};
                border: none;
            }}
            """
        )
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        # ── Barra de topo com botão voltar ────────────────────────────────────
        barra_topo = QWidget()
        barra_topo.setFixedHeight(40)
        lay_topo = QHBoxLayout(barra_topo)
        lay_topo.setContentsMargins(12, 0, 12, 0)

        btn_voltar = QPushButton("← Voltar")
        btn_voltar.setCursor(Qt.PointingHandCursor)
        btn_voltar.setFixedWidth(90)
        btn_voltar.clicked.connect(self.voltar.emit)

        lbl_titulo = QLabel("Novo Projeto")

        lay_topo.addWidget(btn_voltar)
        lay_topo.addSpacing(12)
        lay_topo.addWidget(lbl_titulo)
        lay_topo.addStretch()
        raiz.addWidget(barra_topo)

        sep_topo = QFrame()
        sep_topo.setFrameShape(QFrame.HLine)
        sep_topo.setFixedHeight(1)
        raiz.addWidget(sep_topo)

        # ── Scroll principal ──────────────────────────────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        corpo = QWidget()
        scroll.setWidget(corpo)
        raiz.addWidget(scroll, 1)

        # ── Duas colunas: configuração herdada + templates ───────────────────
        lay_corpo = QHBoxLayout(corpo)
        lay_corpo.setContentsMargins(54, 34, 54, 34)
        lay_corpo.setSpacing(34)
        lay_corpo.setAlignment(Qt.AlignTop)

        # ── COLUNA ESQUERDA ───────────────────────────────────────────────────
        col_esq = QVBoxLayout()
        col_esq.setSpacing(10)
        col_esq.setAlignment(Qt.AlignTop)

        col_esq.addWidget(self._rotulo_secao("PROJETO"))
        col_esq.addSpacing(12)

        col_esq.addWidget(self._rotulo_campo("Nome do diretório"))
        col_esq.addSpacing(4)
        self._campo_diretorio = QLineEdit()
        self._campo_diretorio.setPlaceholderText("Ex: meu_projeto")
        self._campo_diretorio.setFixedHeight(30)
        col_esq.addWidget(self._campo_diretorio)
        self._campo_diretorio.setToolTip(
            "Sugerido a partir do nome do projeto. Você também pode personalizar."
        )
        self._campo_diretorio.textEdited.connect(self._ao_editar_nome_diretorio)

        col_esq.addSpacing(10)
        col_esq.addWidget(self._rotulo_campo("Nome do projeto"))
        col_esq.addSpacing(4)
        self._campo_nome_projeto = QLineEdit()
        self._campo_nome_projeto.setPlaceholderText("Ex: Minha aplicação")
        self._campo_nome_projeto.setFixedHeight(30)
        self._campo_nome_projeto.textChanged.connect(
            self._sugerir_diretorio_pelo_nome
        )
        col_esq.addWidget(self._campo_nome_projeto)

        col_esq.addSpacing(10)
        col_esq.addWidget(self._rotulo_campo("Descrição do projeto (opcional)"))
        col_esq.addSpacing(4)
        self._campo_descricao_projeto = QLineEdit()
        self._campo_descricao_projeto.setPlaceholderText(
            "Usada em {{descricao}} nos templates e na publicação do GitHub"
        )
        self._campo_descricao_projeto.setFixedHeight(30)
        col_esq.addWidget(self._campo_descricao_projeto)

        col_esq.addSpacing(18)
        col_esq.addWidget(self._rotulo_secao("CONFIGURAÇÃO HERDADA"))
        col_esq.addSpacing(12)

        col_esq.addWidget(self._rotulo_campo("Destino escolhido na janela inicial"))
        col_esq.addSpacing(4)
        self._campo_destino = QLabel("—")
        self._campo_destino.setWordWrap(True)
        self._campo_destino.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._campo_destino.setStyleSheet(
            f"color: {self._cfr}; background: transparent;"
            " padding: 6px 0; font-size: 11px;"
        )
        col_esq.addWidget(self._campo_destino)

        col_esq.addSpacing(10)
        col_esq.addWidget(self._rotulo_campo("Python usado para criar a .venv"))
        col_esq.addSpacing(4)
        bloco_python = QFrame()
        bloco_python.setObjectName("blocoPythonHerdado")
        bloco_python.setStyleSheet(
            f"QFrame#blocoPythonHerdado {{ background: {self._cinput};"
            f" border: 1px solid {self._cvd}; border-radius: 5px; }}"
        )
        lay_python = QVBoxLayout(bloco_python)
        lay_python.setContentsMargins(10, 7, 10, 7)
        lay_python.setSpacing(3)
        self._label_config_python_nome = QLabel("—")
        self._label_config_python_nome.setStyleSheet(
            f"color: {self._ctx}; background: transparent; font-size: 12px;"
            " font-weight: 700;"
        )
        self._label_config_python_path = QLabel("—")
        self._label_config_python_path.setWordWrap(True)
        self._label_config_python_path.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self._label_config_python_path.setStyleSheet(
            f"color: {self._cvd}; background: transparent; font-size: 10px;"
        )
        lay_python.addWidget(self._label_config_python_nome)
        lay_python.addWidget(self._label_config_python_path)
        col_esq.addWidget(bloco_python)

        col_esq.addSpacing(12)
        aviso_config = QLabel(
            "Essas configurações vêm da janela inicial e não podem ser alteradas aqui."
        )
        aviso_config.setWordWrap(True)
        aviso_config.setStyleSheet(
            f"color: {self._cfr}; background: transparent; font-size: 10px;"
        )
        col_esq.addWidget(aviso_config)

        col_esq.addSpacing(20)
        col_esq.addWidget(self._separador())
        col_esq.addSpacing(14)

        self._btn_criar = QPushButton("✦  Criar Projeto")
        self._btn_criar.setFixedHeight(36)
        self._btn_criar.setCursor(Qt.PointingHandCursor)
        self._btn_criar.setStyleSheet(
            f"QPushButton {{ background: {self._cvd}; color: {self._cf};"
            " border: none; border-radius: 5px; font-size: 12px; font-weight: 700;"
            " padding: 0 14px; }"
            f"QPushButton:hover {{ background: {self._chv}; color: {self._ctx}; }}"
            f"QPushButton:disabled {{ background: {self._cbd};"
            f" color: {self._cfr}; }}"
        )
        self._btn_criar.clicked.connect(self._ao_criar)
        col_esq.addWidget(self._btn_criar)

        # Progresso
        self._area_progresso = QWidget()
        self._area_progresso.setVisible(False)
        lay_prog = QVBoxLayout(self._area_progresso)
        lay_prog.setContentsMargins(0, 12, 0, 0)
        lay_prog.setSpacing(4)
        self._label_progresso = QLabel("⏳ Iniciando...")
        self._progressbar = QProgressBar()
        self._progressbar.setRange(0, 0)
        self._progressbar.setFixedHeight(5)
        self._progressbar.setTextVisible(False)
        self._label_resultado = QLabel("")
        self._label_resultado.setStyleSheet(
            f"color: {self._cvd}; font-size: 11px;"
        )
        lay_prog.addWidget(self._label_progresso)
        lay_prog.addWidget(self._progressbar)
        lay_prog.addWidget(self._label_resultado)
        col_esq.addWidget(self._area_progresso)
        col_esq.addStretch()

        # ── SEPARADOR VERTICAL ────────────────────────────────────────────────
        vsep = QFrame()
        vsep.setFrameShape(QFrame.VLine)
        vsep.setFixedWidth(1)

        # ── COLUNA DIREITA: templates ─────────────────────────────────────────
        col_dir = QVBoxLayout()
        col_dir.setSpacing(10)
        col_dir.setAlignment(Qt.AlignTop)

        col_dir.addWidget(self._rotulo_secao("ARQUIVOS DO PROJETO"))
        col_dir.addSpacing(6)

        lbl_desc = QLabel(
            "Arquivos criados em todo novo projeto.\n"
            "Clique em ▼ conteúdo para definir o conteúdo inicial de cada arquivo.\n"
            "Use {{nome}} e {{descricao}} no conteúdo para preencher os dados "
            "na criação. Os templates salvos continuam reutilizáveis."
        )
        lbl_desc.setWordWrap(True)
        col_dir.addWidget(lbl_desc)
        col_dir.addSpacing(12)

        self._container_templates = QWidget()
        self._lay_templates = QVBoxLayout(self._container_templates)
        self._lay_templates.setContentsMargins(0, 0, 0, 0)
        self._lay_templates.setSpacing(2)
        col_dir.addWidget(self._container_templates)

        col_dir.addSpacing(8)

        row_add = QHBoxLayout()
        row_add.setSpacing(6)

        btn_add = QPushButton("＋  Arquivo")
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setFixedHeight(28)
        btn_add.clicked.connect(lambda _=False: self._adicionar_linha())
        row_add.addWidget(btn_add)

        btn_add_pasta = QPushButton("📁  Pasta")
        btn_add_pasta.setCursor(Qt.PointingHandCursor)
        btn_add_pasta.setFixedHeight(28)
        btn_add_pasta.clicked.connect(lambda _=False: self._adicionar_pasta())
        row_add.addWidget(btn_add_pasta)

        col_dir.addLayout(row_add)

        col_dir.addSpacing(16)
        col_dir.addWidget(self._separador())
        col_dir.addSpacing(12)

        btn_salvar_tmpl = QPushButton("💾  Salvar templates")
        btn_salvar_tmpl.setFixedHeight(30)
        btn_salvar_tmpl.setCursor(Qt.PointingHandCursor)
        btn_salvar_tmpl.clicked.connect(self._salvar_templates)
        col_dir.addWidget(btn_salvar_tmpl)

        self._lbl_tmpl_ok = QLabel("")
        self._lbl_tmpl_ok.setStyleSheet(
            f"color: {self._cvd}; font-size: 10px;"
        )
        col_dir.addWidget(self._lbl_tmpl_ok)
        col_dir.addStretch()

        lay_corpo.addLayout(col_esq, 1)
        lay_corpo.addWidget(vsep)
        lay_corpo.addLayout(col_dir, 1)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _init_cores(self):
        # O painel deve usar exatamente o mesmo mapa de cores da janela
        # principal/picker. As constantes antigas ficam apenas como fallback
        # para instalações que ainda não carregaram um tema válido.
        self._cf = _tema_cor("interface.fundo", CINZA_ESCURO)
        self._cp = _tema_cor("interface.fundo_painel", self._cf)
        self._ctx = _tema_cor("interface.texto", BRANCO)
        self._cfr = _tema_cor("interface.texto_fraco", COR_CINZA_TEXTO)
        self._cvd = _tema_cor("interface.texto_destaque", COR_SUCESSO)
        self._cbd = _tema_cor("interface.borda", BORDA_GERAL)
        self._chv = _tema_cor("interface.fundo_item_hover", self._cp)
        self._cinput = _tema_cor("interface.inputs", self._cp)
        self._cbutton = _tema_cor(
            "interface.botao_padrao_fundo",
            _tema_cor("interface.inputs", self._cp),
        )

    def _rotulo_secao(self, texto: str) -> QLabel:
        lbl = QLabel(texto)
        lbl.setStyleSheet(
            f"font-size: 9px; font-weight: 700;"
            f" color: {_tema_cor('interface.texto_fraco', COR_SEPARADOR)};"
            " letter-spacing: 1.8px;"
        )

        return lbl

    def _rotulo_campo(self, texto: str) -> QLabel:
        lbl = QLabel(texto)
        lbl.setStyleSheet(
            f"color: {_tema_cor('interface.texto', BRANCO)};"
            " font-size: 11px; font-weight: 500;"
        )

        return lbl

    def _separador(self) -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.HLine)
        f.setFixedHeight(1)

        return f

    # ── Templates ─────────────────────────────────────────────────────────────

    def _carregar_templates(self):
        for linha in list(self._linhas_template):
            self._lay_templates.removeWidget(linha)
            linha.deleteLater()
        self._linhas_template.clear()
        for tmpl in _carregar_templates():
            if tmpl.get("tipo") == "pasta":
                self._adicionar_pasta(
                    tmpl.get("nome", ""),
                    tmpl.get("filhos", []),
                )
            else:
                self._adicionar_linha(
                    tmpl.get("nome", ""),
                    tmpl.get("ext", ".py"),
                    tmpl.get("conteudo", ""),
                )

    def _adicionar_linha(
        self,
        nome: str = "",
        ext: str = ".py",
        conteudo: str = "",
    ):
        linha = _LinhaTemplate(nome, ext, conteudo, self)
        linha.removido.connect(self._remover_linha)
        self._linhas_template.append(linha)
        self._lay_templates.addWidget(linha)

    def _adicionar_pasta(self, nome: str = "", filhos: list | None = None):
        pasta = _LinhaPasta(nome, filhos or [], self)
        pasta.removido.connect(self._remover_linha)
        self._linhas_template.append(pasta)
        self._lay_templates.addWidget(pasta)

    def _remover_linha(self, linha):
        if linha in self._linhas_template:
            self._linhas_template.remove(linha)
        self._lay_templates.removeWidget(linha)
        linha.deleteLater()

    def _salvar_templates(self):
        dados = self._templates_atuais()
        _salvar_templates(dados)
        self._carregar_templates()
        self._lbl_tmpl_ok.setText("✔  Salvo")
        QTimer.singleShot(2500, lambda: self._lbl_tmpl_ok.setText(""))

    def _templates_atuais(self) -> list[dict]:
        itens = []
        for linha in self._linhas_template:
            dados = linha.dados()
            if dados["nome"]:
                itens.append(dados)
        return itens

    # ── Criação do projeto ────────────────────────────────────────────────────

    # ⚠️  função grande (88 linhas)
    def _ao_criar(self):
        nome_diretorio = self._campo_diretorio.text().strip()
        nome_projeto = self._campo_nome_projeto.text().strip()
        descricao_projeto = self._campo_descricao_projeto.text().strip()
        destino = self._campo_destino.text().strip()
        python = self._python_selecionado.strip()

        erros = []
        if not nome_diretorio:
            erros.append("• Informe o nome do diretório.")
        elif not nome_diretorio_valido(nome_diretorio):
            erros.append(
                "• O nome do diretório deve ser uma única pasta e não pode "
                "conter caracteres inválidos."
            )
        if not nome_projeto:
            erros.append("• Informe o nome do projeto.")
        if not destino:
            erros.append("• Escolha a pasta de destino.")
        if self._exigir_python and not python:
            erros.append("• Selecione ou informe um interpretador Python.")
        elif python and not os.path.isfile(python):
            erros.append(f"• Interpretador não encontrado:\n  {python}")

        templates = self._templates_atuais()

        if erros:
            QMessageBox.warning(self, "Campos obrigatórios", "\n".join(erros))

            return

        caminho = os.path.join(destino, nome_diretorio)

        if os.path.exists(caminho):
            resp = QMessageBox.question(
                self, "Já existe",
                "Já existe uma pasta com esse nome. Sobrescrever?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if resp == QMessageBox.No:
                return

        try:
            primeiro_py = criar_arquivos_projeto(
                caminho,
                templates,
                {
                    "nome": nome_projeto,
                    "descricao": descricao_projeto,
                },
            )
            salvar_metadados_projeto(
                caminho,
                nome=nome_projeto,
                descricao=descricao_projeto,
            )
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self,
                "Não foi possível criar o projeto",
                f"Falha ao gravar os arquivos do projeto:\n{exc}",
            )

            return

        self._main_py         = primeiro_py
        self._caminho_projeto = caminho

        self._btn_criar.setEnabled(False)
        self._campo_diretorio.setReadOnly(True)
        self._campo_nome_projeto.setReadOnly(True)
        self._campo_descricao_projeto.setReadOnly(True)

        self._area_progresso.setVisible(True)
        self._label_resultado.setText("")

        self.criar_projeto.emit(nome_diretorio, destino, python)

    def _ao_venv_criado(self, caminho: str):
        self._label_progresso.setText("✔  Ambiente virtual criado.")
        self._progressbar.setRange(0, 1)
        self._progressbar.setValue(1)
        self._label_resultado.setText(f"Projeto pronto em: {caminho}")

    def _ao_venv_erro(self, msg: str):
        self._label_progresso.setText("⚠️  Ambiente virtual não criado.")
        self._progressbar.setRange(0, 1)
        self._progressbar.setValue(1)
        self._label_resultado.setText(
            "Projeto aberto sem .venv — crie manualmente depois (Ctrl+Alt+A)."
        )
        from LOG_.log import log
        log.warning(f"[PainelNovoProjeto] venv falhou: {msg}")


class DialogoConteudoTemplate(QDialog):
    """Modal para editar nome, extensão e conteúdo de um arquivo-template."""

    def __init__(self, arquivo: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar arquivo do template")
        self.setMinimumSize(440, 360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(8)

        layout.addWidget(QLabel("Nome do arquivo"))
        self._nome = QLineEdit(str(arquivo.get("nome", "")))
        self._nome.setPlaceholderText("Ex.: main")
        layout.addWidget(self._nome)

        layout.addWidget(QLabel("Extensão (vazia para arquivo sem extensão)"))
        self._extensao = QLineEdit(str(arquivo.get("ext", ".py")))
        self._extensao.setPlaceholderText(".py")
        layout.addWidget(self._extensao)

        layout.addWidget(QLabel("Conteúdo inicial"))
        self._conteudo = QPlainTextEdit()
        self._conteudo.setPlaceholderText(
            "Você pode usar {{nome}} e {{descricao}}; "
            "os valores serão preenchidos ao criar o projeto."
        )
        self._conteudo.setPlainText(str(arquivo.get("conteudo", "")))
        self._conteudo.setStyleSheet("font-family: Consolas, monospace;")
        layout.addWidget(self._conteudo, 1)

        ajuda = QLabel(
            "Marcadores disponíveis: {{nome}} e {{descricao}}."
        )
        ajuda.setWordWrap(True)
        ajuda.setStyleSheet(
            f"color: {_tema_cor('interface.texto_fraco', '#7094A1')};"
        )
        layout.addWidget(ajuda)

        botoes = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        botoes.button(QDialogButtonBox.Save).setText("Salvar")
        botoes.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botoes.accepted.connect(self.accept)
        botoes.rejected.connect(self.reject)
        layout.addWidget(botoes)

    def valores(self) -> dict[str, str]:
        return {
            "nome": self._nome.text().strip(),
            "ext": self._extensao.text().strip(),
            "conteudo": self._conteudo.toPlainText(),
        }


class EditorTemplatesProjeto(QWidget):
    """Árvore visual editável dos arquivos incluídos em novos projetos."""

    _MARCADOR_VENV = "hen-preview-venv"
    _MARCADOR_HEN = "hen-preview-system"
    _PASTAS_RAIZ_RESERVADAS = frozenset({".venv", ".hen"})

    def __init__(self, parent=None):
        super().__init__(parent)
        self._arvore = ArvoreTemplates(_carregar_templates())
        self._venv_automatica = True

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        titulo = QLabel("Arquivos do Projeto")
        titulo.setStyleSheet("font-size: 13px; font-weight: 700;")
        layout.addWidget(titulo)

        descricao = QLabel(
            "Estrutura criada em cada projeto. Edite arquivos para inserir "
            "{{nome}} e {{descricao}}."
        )
        descricao.setWordWrap(True)
        descricao.setStyleSheet(
            f"color: {_tema_cor('interface.texto_fraco', '#7094A1')};"
            " font-size: 10px;"
        )
        layout.addWidget(descricao)

        linha_criar = QHBoxLayout()
        self._btn_arquivo = QPushButton("＋ Arquivo")
        self._btn_pasta = QPushButton("＋ Pasta")
        self._btn_arquivo.clicked.connect(self._adicionar_arquivo)
        self._btn_pasta.clicked.connect(self._adicionar_pasta)
        linha_criar.addWidget(self._btn_arquivo)
        linha_criar.addWidget(self._btn_pasta)
        layout.addLayout(linha_criar)

        linha_editar = QHBoxLayout()
        self._btn_editar = QPushButton("Editar")
        self._btn_remover = QPushButton("Remover")
        self._btn_salvar = QPushButton("Salvar templates")
        self._btn_editar.clicked.connect(self._editar_selecionado)
        self._btn_remover.clicked.connect(self._remover_selecionado)
        self._btn_salvar.clicked.connect(self._salvar_templates)
        linha_editar.addWidget(self._btn_editar)
        linha_editar.addWidget(self._btn_remover)
        linha_editar.addWidget(self._btn_salvar)
        layout.addLayout(linha_editar)

        fundo = _tema_cor(
            "painel_arquivos.fundo",
            _tema_cor("editor.fundo", "#0a0a0a"),
        )
        texto = _tema_cor(
            "painel_arquivos.texto",
            _tema_cor("editor.texto", "#e0e0e0"),
        )
        hover = _tema_cor(
            "painel_arquivos.item_hover",
            _tema_cor("interface.fundo_item_hover", "#1a1a2e"),
        )
        selecionado = _tema_cor(
            "painel_arquivos.item_selecionado",
            _tema_cor("editor.selecao", "#264f78"),
        )
        linha = _tema_cor(
            "painel_arquivos.rodape_texto",
            _tema_cor("interface.borda", "#555555"),
        )

        moldura_arvore = QFrame()
        moldura_arvore.setObjectName("molduraArvoreProjeto")
        moldura_arvore.setStyleSheet(
            f"QFrame#molduraArvoreProjeto {{ background-color: {fundo};"
            f" border: 1px solid {linha}; border-radius: 3px; }}"
        )
        layout_arvore = QVBoxLayout(moldura_arvore)
        layout_arvore.setContentsMargins(4, 4, 4, 4)
        layout_arvore.setSpacing(0)

        self._tree = QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setMinimumHeight(220)
        self._tree.setIndentation(16)
        self._tree.setStyleSheet(
            f"QTreeWidget {{ background-color: {fundo}; color: {texto};"
            " border: none; }"
            "QTreeWidget::item { padding: 2px 4px; }"
            f"QTreeWidget::item:hover {{ background-color: {hover}; }}"
            f"QTreeWidget::item:selected {{ background-color: {selecionado}; }}"
            f"QTreeWidget::branch:has-siblings:!adjoins-item,"
            f"QTreeWidget::branch:has-siblings:adjoins-item {{"
            f" border-left: 1px solid {linha}; }}"
        )
        self._tree.currentItemChanged.connect(self._atualizar_botoes)
        self._tree.itemDoubleClicked.connect(self._ao_abrir_item)
        layout_arvore.addWidget(self._tree, 1)
        layout.addWidget(moldura_arvore, 1)

        self._status = QLabel("")
        self._status.setStyleSheet(
            f"color: {_tema_cor('interface.texto_destaque', '#4ec994')};"
            " font-size: 10px;"
        )
        layout.addWidget(self._status)

        self._reconstruir()

    def templates_atuais(self) -> list[dict]:
        return self._arvore.dados()

    def set_venv_automatica(self, ativa: bool) -> None:
        """Mostra a pasta virtual na prévia só quando ela será criada."""
        ativa = bool(ativa)
        if ativa == self._venv_automatica:
            return
        self._venv_automatica = ativa
        self._reconstruir()

    def _reconstruir(self, selecionar: tuple[int, ...] | None = None) -> None:
        self._tree.clear()

        if self._venv_automatica:
            venv = QTreeWidgetItem([".venv"])
            venv.setData(0, Qt.UserRole, self._MARCADOR_VENV)
            venv.setToolTip(
                0,
                "Ambiente virtual que será criado automaticamente para o projeto.",
            )
            try:
                icone = icone_tema(
                    "mdi.package-variant",
                    color="#8BC34A",
                    scale_factor=1.0,
                )
                if not icone.isNull():
                    venv.setIcon(0, icone)
            except Exception:
                pass
            self._tree.addTopLevelItem(venv)

        hen = QTreeWidgetItem([".hen"])
        hen.setData(0, Qt.UserRole, self._MARCADOR_HEN)
        hen.setToolTip(
            0,
            "Pasta interna criada automaticamente para os dados do projeto.",
        )
        try:
            icone = icone_tema(
                "mdi.skip-next",
                color="#E59400",
                scale_factor=1.0,
            )
            if not icone.isNull():
                hen.setIcon(0, icone)
        except Exception:
            pass
        self._tree.addTopLevelItem(hen)

        def adicionar(itens: list[dict], pai, prefixo: tuple[int, ...]) -> None:
            for indice, dados in enumerate(itens):
                caminho = prefixo + (indice,)
                nome = str(dados.get("nome", ""))
                pasta = dados.get("tipo") == "pasta"
                if pai is None and nome in self._PASTAS_RAIZ_RESERVADAS:
                    continue
                texto = f"📁  {nome}" if pasta else (
                    f"📄  {nome}{dados.get('ext', '.py')}"
                )
                item = QTreeWidgetItem([texto])
                item.setData(0, Qt.UserRole, caminho)
                if pai is None:
                    self._tree.addTopLevelItem(item)
                else:
                    pai.addChild(item)
                if pasta:
                    adicionar(dados.get("filhos", []), item, caminho)

        adicionar(self._arvore.dados(), None, ())
        self._tree.expandAll()
        if selecionar is not None:
            for item in self._percorrer_itens():
                if self._caminho(item) == selecionar:
                    self._tree.setCurrentItem(item)
                    break
        self._atualizar_botoes()

    def _percorrer_itens(self):
        fila = [
            self._tree.topLevelItem(indice)
            for indice in range(self._tree.topLevelItemCount())
        ]
        while fila:
            item = fila.pop(0)
            yield item
            fila.extend(
                item.child(indice) for indice in range(item.childCount())
            )

    @staticmethod
    def _caminho(item) -> tuple[int, ...] | None:
        if item is None:
            return None
        caminho = item.data(0, Qt.UserRole)
        if caminho in (
            EditorTemplatesProjeto._MARCADOR_VENV,
            EditorTemplatesProjeto._MARCADOR_HEN,
        ):
            return None
        return tuple(caminho) if caminho is not None else None

    def _item_selecionado(self) -> tuple[tuple[int, ...] | None, dict | None]:
        caminho = self._caminho(self._tree.currentItem())
        if caminho is None:
            return None, None
        return caminho, self._arvore.obter(caminho)

    def _atualizar_botoes(self, *_args) -> None:
        _caminho, item = self._item_selecionado()
        self._btn_editar.setEnabled(item is not None)
        self._btn_remover.setEnabled(item is not None)

    def _pasta_selecionada(self) -> tuple[int, ...]:
        caminho, item = self._item_selecionado()
        if caminho is None or item is None:
            return ()
        return caminho if item.get("tipo") == "pasta" else caminho[:-1]

    def _adicionar_arquivo(self) -> None:
        caminho = self._arvore.adicionar_arquivo(
            self._pasta_selecionada(),
            nome="novo_arquivo",
            ext=".py",
        )
        self._reconstruir(caminho)

    def _adicionar_pasta(self) -> None:
        caminho = self._arvore.adicionar_pasta(
            self._pasta_selecionada(),
            nome="nova_pasta",
        )
        self._reconstruir(caminho)

    def _ao_abrir_item(self, item: QTreeWidgetItem, _coluna: int) -> None:
        self._editar_item(item)

    def _editar_selecionado(self) -> None:
        self._editar_item(self._tree.currentItem())

    def _editar_item(self, item: QTreeWidgetItem | None) -> None:
        caminho = self._caminho(item)
        if caminho is None:
            return
        dados = self._arvore.obter(caminho)
        if dados.get("tipo") == "pasta":
            nome, aceito = QInputDialog.getText(
                self, "Editar pasta", "Nome da pasta:", text=dados.get("nome", "")
            )
            if aceito and nome.strip():
                self._arvore.atualizar(caminho, nome=nome.strip())
                self._reconstruir(caminho)
            return

        dialogo = DialogoConteudoTemplate(dados, self)
        if dialogo.exec() != QDialog.Accepted:
            return
        aplicar_edicao_modal(self._arvore, caminho, **dialogo.valores())
        self._reconstruir(caminho)

    def _remover_selecionado(self) -> None:
        caminho, dados = self._item_selecionado()
        if caminho is None or dados is None:
            return
        descricao = (
            f"a pasta “{dados.get('nome', '')}” e todo o seu conteúdo"
            if dados.get("tipo") == "pasta"
            else f"o arquivo “{dados.get('nome', '')}{dados.get('ext', '')}”"
        )
        resposta = QMessageBox.question(
            self,
            "Remover item",
            f"Remover {descricao} dos templates?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if resposta != QMessageBox.Yes:
            return
        self._arvore.remover(caminho)
        self._reconstruir()

    def _salvar_templates(self) -> None:
        try:
            self._arvore.salvar(_salvar_templates)
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Não foi possível salvar",
                f"Falha ao salvar os templates:\n{exc}",
            )
            return
        self._status.setText("Templates salvos.")
        QTimer.singleShot(3000, lambda: self._status.setText(""))


class PainelNovoProjeto(QWidget):
    """Formulário de criação embutido na coluna da JanelaPicker."""

    criar_projeto = Signal(str, str, str)
    solicitar_criacao = Signal()

    def __init__(self, templates_provider=None, parent=None):
        super().__init__(parent)
        self._templates_provider = templates_provider or _carregar_templates
        self._python_selecionado = ""
        self._python_versao = ""
        self._exigir_python = False
        self._destino = ""
        self._nome_diretorio_personalizado = False
        self._montar_ui()

    def _cor(self, chave: str, fallback: str) -> str:
        return tema_global().cor(chave, fallback)

    def definir_config(
        self,
        pasta_destino: str,
        python_exe: str,
        python_versao: str = "",
    ) -> None:
        self._destino = (pasta_destino or "").strip()
        self._python_selecionado = (python_exe or "").strip()
        self._python_versao = (python_versao or "").strip()
        self._exigir_python = bool(self._python_selecionado)

    def _montar_ui(self) -> None:
        fundo = _tema_cor("interface.fundo", "#000000")
        texto = _tema_cor("interface.texto", "#EDEEF0")
        fraco = _tema_cor("interface.texto_fraco", "#7094A1")
        destaque = _tema_cor("interface.texto_destaque", "#4ec994")
        entrada = _tema_cor("interface.inputs", "#082C3A")
        borda = _tema_cor("interface.borda", "#303030")
        self.setStyleSheet(
            f"QLineEdit {{ background: {entrada}; color: {texto};"
            f" border: 1px solid {borda}; border-radius: 4px; padding: 6px; }}"
            f"QLabel {{ background: transparent; color: {texto}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        titulo = QLabel("Novo Projeto")
        titulo.setStyleSheet("font-size: 13px; font-weight: 700;")
        layout.addWidget(titulo)

        descricao = QLabel("Defina os dados do projeto que será criado.")
        descricao.setWordWrap(True)
        descricao.setStyleSheet(f"color: {fraco}; font-size: 10px;")
        layout.addWidget(descricao)
        layout.addSpacing(8)

        layout.addWidget(QLabel("Nome do diretório"))
        self._campo_diretorio = QLineEdit()
        self._campo_diretorio.setPlaceholderText("Ex.: meu_projeto")
        self._campo_diretorio.setFixedHeight(32)
        self._campo_diretorio.setToolTip(
            "Nome da pasta criada dentro de Local dos projetos."
        )
        self._campo_diretorio.textEdited.connect(self._ao_editar_diretorio)
        layout.addWidget(self._campo_diretorio)

        layout.addWidget(QLabel("Nome do projeto"))
        self._campo_nome_projeto = QLineEdit()
        self._campo_nome_projeto.setPlaceholderText("Ex.: Minha aplicação")
        self._campo_nome_projeto.setFixedHeight(32)
        self._campo_nome_projeto.textChanged.connect(
            self._sugerir_diretorio_pelo_nome
        )
        layout.addWidget(self._campo_nome_projeto)

        layout.addWidget(QLabel("Descrição (opcional)"))
        self._campo_descricao_projeto = QLineEdit()
        self._campo_descricao_projeto.setPlaceholderText(
            "Usada em {{descricao}} nos templates"
        )
        self._campo_descricao_projeto.setFixedHeight(32)
        layout.addWidget(self._campo_descricao_projeto)

        layout.addStretch(1)

        self._area_progresso = QWidget()
        self._area_progresso.setVisible(False)
        progresso_layout = QVBoxLayout(self._area_progresso)
        progresso_layout.setContentsMargins(0, 0, 0, 0)
        progresso_layout.setSpacing(4)
        self._label_progresso = QLabel("Iniciando...")
        self._progressbar = QProgressBar()
        self._progressbar.setRange(0, 0)
        self._progressbar.setFixedHeight(5)
        self._progressbar.setTextVisible(False)
        self._label_resultado = QLabel("")
        self._label_resultado.setWordWrap(True)
        self._label_resultado.setStyleSheet(f"color: {fraco}; font-size: 10px;")
        progresso_layout.addWidget(self._label_progresso)
        progresso_layout.addWidget(self._progressbar)
        progresso_layout.addWidget(self._label_resultado)
        layout.addWidget(self._area_progresso)

        self._btn_criar = QPushButton("＋  Criar Projeto")
        self._btn_criar.setFixedHeight(42)
        self._btn_criar.setCursor(Qt.PointingHandCursor)
        self._btn_criar.setStyleSheet(
            f"QPushButton {{ background: {destaque}; color: {fundo};"
            " border: none; border-radius: 5px; font-weight: 700;"
            " font-size: 13px; padding: 0 10px; }"
            f"QPushButton:hover {{ border: 1px solid {texto}; }}"
            f"QPushButton:disabled {{ background: {borda}; color: {fraco}; }}"
        )
        self._btn_criar.clicked.connect(self.solicitar_criacao.emit)
        layout.addWidget(self._btn_criar)

    def _ao_editar_diretorio(self, nome: str) -> None:
        self._nome_diretorio_personalizado = bool(nome.strip())
        if not self._nome_diretorio_personalizado:
            self._sugerir_diretorio_pelo_nome(self._campo_nome_projeto.text())

    def _sugerir_diretorio_pelo_nome(self, nome: str) -> None:
        if not self._nome_diretorio_personalizado:
            self._campo_diretorio.setText(sugerir_nome_diretorio(nome))

    def _ao_criar(self) -> None:
        """Compatibilidade do antigo botão: solicita validação à JanelaPicker."""
        self.solicitar_criacao.emit()

    def criar_agora(self) -> None:
        nome_diretorio = self._campo_diretorio.text().strip()
        nome_projeto = self._campo_nome_projeto.text().strip()
        descricao_projeto = self._campo_descricao_projeto.text().strip()
        python = self._python_selecionado

        erros = []
        if not nome_diretorio:
            erros.append("• Informe o nome do diretório.")
        elif not nome_diretorio_valido(nome_diretorio):
            erros.append(
                "• O nome do diretório deve ser uma única pasta e não pode "
                "conter caracteres inválidos."
            )
        if not nome_projeto:
            erros.append("• Informe o nome do projeto.")
        if not self._destino or not os.path.isdir(self._destino):
            erros.append("• Escolha uma pasta de destino válida na Configuração.")
        if self._exigir_python and not python:
            erros.append("• Selecione ou informe um interpretador Python.")
        elif python and not os.path.isfile(python):
            erros.append(f"• Interpretador não encontrado:\n  {python}")

        if erros:
            QMessageBox.warning(self, "Campos obrigatórios", "\n".join(erros))
            return

        caminho = os.path.join(self._destino, nome_diretorio)
        if os.path.exists(caminho):
            resposta = QMessageBox.question(
                self,
                "Já existe",
                "Já existe uma pasta com esse nome. Sobrescrever?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if resposta != QMessageBox.Yes:
                return

        try:
            primeiro_py = criar_arquivos_projeto(
                caminho,
                self._templates_provider(),
                {"nome": nome_projeto, "descricao": descricao_projeto},
            )
            salvar_metadados_projeto(
                caminho,
                nome=nome_projeto,
                descricao=descricao_projeto,
            )
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self,
                "Não foi possível criar o projeto",
                f"Falha ao gravar os arquivos do projeto:\n{exc}",
            )
            return

        self._main_py = primeiro_py
        self._caminho_projeto = caminho
        self._btn_criar.setEnabled(False)
        self._campo_diretorio.setReadOnly(True)
        self._campo_nome_projeto.setReadOnly(True)
        self._campo_descricao_projeto.setReadOnly(True)
        self._area_progresso.setVisible(True)
        self._label_resultado.setText("")
        self.criar_projeto.emit(nome_diretorio, self._destino, python)

    def _ao_venv_criado(self, caminho: str) -> None:
        self._label_progresso.setText("✔  Ambiente virtual criado.")
        self._progressbar.setRange(0, 1)
        self._progressbar.setValue(1)
        self._label_resultado.setText(f"Projeto pronto em: {caminho}")

    def _ao_venv_erro(self, msg: str) -> None:
        self._label_progresso.setText("⚠  Ambiente virtual não criado.")
        self._progressbar.setRange(0, 1)
        self._progressbar.setValue(1)
        self._label_resultado.setText(
            "Projeto aberto sem .venv — configure o ambiente manualmente."
        )
        _log("_ao_venv_erro", f"venv falhou: {msg}")
