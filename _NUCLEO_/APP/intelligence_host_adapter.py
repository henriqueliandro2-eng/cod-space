"""Fronteira entre o motor de IA e as capacidades opcionais da IDE."""

from __future__ import annotations

import html
import importlib
import importlib.machinery
import os
import pathlib
import re
import subprocess
import sys
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from glob import glob
from typing import Callable, Sequence

from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult

_PACKAGE_SPEC = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_.-]*"
    r"(?:\[[A-Za-z0-9_,.-]+\])?"
    r"(?:\s*(?:==|>=|<=|~=|!=|>|<)\s*[A-Za-z0-9.*+!-]+)?"
)


class LegacyMainWindowIntelligenceHost:
    """Adapta a MainWindow para o contrato IntelligenceHost.

    O motor não recebe a janela, a árvore, o editor ou o widget de terminal.
    Cada chamada consulta o perfil ativo e devolve CapabilityUnavailable
    quando o motor correspondente não pode prestar o serviço.
    """

    def __init__(self, window: object):
        self._window = window
        self._painel_ia = None
        self._painel_hen = None
        self._processes: list[object] = []

    def anexar_paineis(self, painel_ia=None, painel_hen=None) -> None:
        self._painel_ia = painel_ia
        self._painel_hen = painel_hen

    def _motor_ativo(self, nome: str) -> bool:
        loader = getattr(self._window, "_motor_loader", None)
        consultar = getattr(loader, "motor_ativo", None)
        if not callable(consultar):
            return False
        try:
            return bool(consultar(nome))
        except (KeyError, ValueError):
            return False

    @staticmethod
    def _indisponivel(capacidade: str, motor: str) -> CapabilityUnavailable:
        return CapabilityUnavailable(
            capacidade,
            f"O motor {motor} está desativado ou indisponível no perfil ativo.",
        )

    @property
    def project_path(self) -> str | None:
        return getattr(self._window, "current_project_path", None) or None

    @property
    def active_file_path(self) -> str | None | CapabilityUnavailable:
        if not self._motor_ativo("EDITORES"):
            return self._indisponivel("active_file_path", "EDITORES")
        tabs = getattr(self._window, "tabs", None)
        widget = tabs.currentWidget() if tabs is not None else None
        path = getattr(widget, "file_path", None) if widget is not None else None
        return path or None

    def set_project(self, path: str | None) -> EditorActionResult:
        for panel in (self._painel_ia, self._painel_hen):
            if panel is None:
                continue
            setter = getattr(panel, "set_projeto", None)
            if callable(setter):
                try:
                    setter(path)
                except (OSError, RuntimeError, TypeError, ValueError) as exc:
                    return CapabilityUnavailable(
                        "set_project",
                        f"Não foi possível atualizar o contexto da IA: {exc}",
                    )
        return None

    def set_active_file(self, path: str | None) -> EditorActionResult:
        if not self._motor_ativo("EDITORES"):
            if self._painel_ia is not None:
                setter = getattr(self._painel_ia, "set_editor", None)
                if callable(setter):
                    setter(None)
            return self._indisponivel("active_file_path", "EDITORES")
        if self._painel_ia is not None:
            setter = getattr(self._painel_ia, "set_editor", None)
            if callable(setter):
                setter(path)
        return None

    def set_active_file_context(
        self,
        path: str | None,
        lines: tuple[int, int] | None = None,
        content: str | None = None,
    ) -> EditorActionResult:
        resultado = self.set_active_file(path)
        if isinstance(resultado, CapabilityUnavailable):
            return resultado
        atualizar = getattr(self._painel_ia, "atualizar_contexto_editor", None)
        if callable(atualizar):
            atualizar(path, lines, content)
        return None

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ) -> EditorActionResult:
        janela = self._window
        carregar = getattr(janela, "_carregar_paineis_inteligencia", None)
        if not callable(carregar) or not carregar():
            return CapabilityUnavailable(
                "anexar_contexto_chat",
                "O painel de IA não pôde ser inicializado.",
            )
        if not self._motor_ativo("INTELIGENCIA_ARTIFICIAL"):
            return self._indisponivel(
                "anexar_contexto_chat", "INTELIGENCIA_ARTIFICIAL"
            )
        painel = self._painel_ia
        anexar = getattr(painel, "anexar_contexto_chat", None)
        if not callable(anexar):
            return CapabilityUnavailable(
                "anexar_contexto_chat",
                "O painel de IA não oferece anexos de contexto.",
            )
        alternar = getattr(janela, "alternar_painel_ia", None)
        card = getattr(janela, "_card_ia", None)
        if card is not None and not card.isVisible() and callable(alternar):
            alternar()
        anexar(
            tipo,
            titulo,
            caminho=caminho,
            linhas=linhas,
            conteudo=conteudo,
            focar_input=focar_input,
        )
        return None

    def open_file(self, path: str) -> EditorActionResult:
        if not self._motor_ativo("EDITORES"):
            return self._indisponivel("open_file", "EDITORES")
        host = getattr(self._window, "_editor_host", None)
        abrir = getattr(host, "open_file", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_file", "O host do editor não está disponível."
            )
        try:
            return abrir(path)
        except Exception as exc:
            return CapabilityUnavailable(
                "open_file", f"Não foi possível abrir o arquivo: {exc}"
            )

    def apply_editor_patch(
        self, path: str, before: str, after: str
    ) -> EditorActionResult:
        if not self._motor_ativo("EDITORES"):
            return self._indisponivel("apply_editor_patch", "EDITORES")
        raiz = self.project_path
        if not raiz:
            return CapabilityUnavailable(
                "apply_editor_patch", "Abra um projeto antes de editar arquivos."
            )
        alvo = os.path.realpath(path)
        try:
            raiz_real = os.path.realpath(raiz)
            if os.path.commonpath((raiz_real, alvo)) != raiz_real:
                return CapabilityUnavailable(
                    "apply_editor_patch", "O arquivo está fora da raiz do projeto."
                )
        except ValueError:
            return CapabilityUnavailable(
                "apply_editor_patch", "O arquivo não pertence à raiz do projeto."
            )

        tabs = getattr(self._window, "tabs", None)
        editores = getattr(tabs, "editores", {})
        editor = next(
            (
                candidato
                for candidato in editores.values()
                if os.path.realpath(getattr(candidato, "file_path", "") or "") == alvo
            ),
            None,
        )
        if editor is None:
            return CapabilityUnavailable(
                "apply_editor_patch", "O arquivo não está aberto em um editor."
            )

        texto = editor.toPlainText()
        posicao = texto.find(before)
        if posicao < 0:
            return CapabilityUnavailable(
                "apply_editor_patch", "O trecho original não foi encontrado no editor."
            )

        from PySide6.QtGui import QTextCursor

        cursor = QTextCursor(editor.document())
        cursor.setPosition(posicao)
        cursor.setPosition(posicao + len(before), QTextCursor.KeepAnchor)
        cursor.beginEditBlock()
        cursor.insertText(after)
        cursor.endEditBlock()
        editor.setTextCursor(cursor)

        try:
            pathlib.Path(alvo).write_text(
                editor.toPlainText(), encoding="utf-8"
            )
        except OSError as exc:
            return CapabilityUnavailable(
                "apply_editor_patch",
                f"O editor foi atualizado, mas o arquivo não pôde ser salvo: {exc}",
            )
        return None

    def open_path(self, path: str) -> EditorActionResult:
        raiz = self.project_path
        if not raiz:
            return CapabilityUnavailable(
                "open_path", "Abra um projeto antes de navegar por seus arquivos."
            )
        alvo = os.path.abspath(path if os.path.isabs(path) else os.path.join(raiz, path))
        try:
            if os.path.commonpath((os.path.abspath(raiz), alvo)) != os.path.abspath(raiz):
                return CapabilityUnavailable(
                    "open_path", "O caminho está fora da raiz do projeto."
                )
        except ValueError:
            return CapabilityUnavailable(
                "open_path", "O caminho não pertence à raiz do projeto."
            )
        if os.path.isdir(alvo):
            arvore = getattr(self._window, "painel_arquivos", None)
            revelar = getattr(arvore, "revelar_arquivo", None)
            if not callable(revelar):
                return CapabilityUnavailable(
                    "open_path", "A árvore de arquivos do núcleo não está disponível."
                )
            try:
                revelar(alvo)
            except Exception as exc:
                return CapabilityUnavailable(
                    "open_path", f"Não foi possível navegar até a pasta: {exc}"
                )
            return None
        if not os.path.isfile(alvo):
            return CapabilityUnavailable("open_path", "O arquivo não existe.")
        return self.open_file(alvo)

    def refresh_file_tree(self, path: str | None = None) -> EditorActionResult:
        if not self.project_path:
            return CapabilityUnavailable(
                "refresh_file_tree", "Nenhum projeto está aberto."
            )
        arvore = getattr(self._window, "painel_arquivos", None)
        atualizar = getattr(arvore, "set_projeto", None)
        if not callable(atualizar):
            return CapabilityUnavailable(
                "refresh_file_tree", "A árvore de arquivos não está disponível."
            )
        caminho = path or self.project_path
        if not caminho:
            return CapabilityUnavailable(
                "refresh_file_tree", "Nenhum projeto está aberto."
            )
        try:
            atualizar(caminho)
        except Exception as exc:
            return CapabilityUnavailable(
                "refresh_file_tree", f"Não foi possível atualizar a árvore: {exc}"
            )
        return None

    def refresh_git(self) -> EditorActionResult:
        if not self._motor_ativo("GITS"):
            return self._indisponivel("refresh_git", "GITS")
        painel = getattr(self._window, "painel_git", None)
        atualizar = getattr(painel, "atualizar_git", None)
        if not callable(atualizar):
            return CapabilityUnavailable(
                "refresh_git", "O painel Git não está disponível."
            )
        try:
            resultado = atualizar()
        except Exception as exc:
            return CapabilityUnavailable(
                "refresh_git", f"Não foi possível atualizar o painel Git: {exc}"
            )
        return (
            resultado
            if isinstance(resultado, CapabilityUnavailable)
            else None
        )

    @staticmethod
    def _confirmar_operacao(titulo: str, comando: str, projeto: str) -> bool:
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup

        return HenPopup.confirmar(
            titulo,
            f"A IA solicitou a execução de:<br><br><code>{html.escape(comando)}</code>",
            informativo=(
                "A operação será iniciada na pasta do projeto atual:<br>"
                f"<code>{html.escape(projeto)}</code>"
            ),
        )

    def run_project_command(
        self,
        command: str,
        *,
        shell: str,
        label: str,
        on_finished: Callable[[int, str], object],
    ) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel("run_project_command", "TERMINAIS")
        raiz = self.project_path
        if not raiz:
            return CapabilityUnavailable(
                "run_project_command", "Abra um projeto antes de executar comandos."
            )
        terminais = getattr(self._window, "terminal_tabs", None)
        if terminais is None or not getattr(terminais, "terminal_disponivel", False):
            return CapabilityUnavailable(
                "run_project_command", "O painel de terminais não está disponível."
            )
        comando = command.strip()
        if not comando:
            return CapabilityUnavailable(
                "run_project_command", "O comando está vazio."
            )
        if not self._confirmar_operacao(
            "Confirmar comando da IA", comando, raiz
        ):
            return CapabilityUnavailable(
                "run_project_command", "Execução cancelada pelo usuário."
            )

        widget = terminais.obter_ou_criar_saida(nome=label)
        widget.clear()
        widget.imprimir_separador(comando)
        terminais.setVisible(True)
        try:
            widget.processo_terminou_sinal.disconnect(widget._ia_host_callback)
        except (AttributeError, RuntimeError):
            pass

        def terminou(code, _widget=widget):
            resultado = _widget.resultado_processo()
            saida = "\n".join(
                parte
                for parte in (resultado.get("stdout", ""), resultado.get("stderr", ""))
                if parte
            )
            on_finished(int(code), saida)

        widget._ia_host_callback = terminou
        widget.processo_terminou_sinal.connect(terminou)
        if shell.lower() in {"powershell", "pwsh", "ps1"}:
            widget.executar_pwsh(comando, cwd=raiz)
        else:
            widget.executar_comando(comando, cwd=raiz)
        return None

    def run_git_command(
        self,
        command: str,
        *,
        on_finished: Callable[[int, str], object],
    ) -> EditorActionResult:
        if not self._motor_ativo("GITS"):
            return self._indisponivel("run_git_command", "GITS")
        raiz = self.project_path
        painel = getattr(self._window, "painel_git", None)
        if not raiz or not getattr(painel, "disponivel", False):
            return CapabilityUnavailable(
                "run_git_command", "Git ou projeto não está disponível."
            )
        comando = command.strip()
        if not comando:
            return CapabilityUnavailable("run_git_command", "O comando está vazio.")
        if not self._confirmar_operacao(
            "Confirmar operação Git", comando, raiz
        ):
            return CapabilityUnavailable(
                "run_git_command", "Operação Git cancelada pelo usuário."
            )

        from PySide6.QtCore import QProcess

        processo = QProcess(self._window)
        processo.setWorkingDirectory(raiz)
        saida: list[str] = []
        processo.readyReadStandardOutput.connect(
            lambda p=processo: saida.append(
                bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace")
            )
        )
        processo.readyReadStandardError.connect(
            lambda p=processo: saida.append(
                bytes(p.readAllStandardError()).decode("utf-8", errors="replace")
            )
        )

        def terminou(code, _status):
            texto = "".join(saida)
            on_finished(int(code), texto)
            if processo in self._processes:
                self._processes.remove(processo)
            self.refresh_file_tree()
            self.refresh_git()

        processo.finished.connect(terminou)
        if os.name == "nt":
            processo.setNativeArguments(f'/S /C "{comando}"')
            processo.start("cmd")
        else:
            processo.start("sh", ["-c", comando])
        self._processes.append(processo)
        return None

    def package_installed(self, package: str) -> bool | CapabilityUnavailable:
        if not self._motor_ativo("AMBIENTE_python"):
            return self._indisponivel("package_installed", "AMBIENTE_python")
        if not _PACKAGE_SPEC.fullmatch(package.strip()):
            return CapabilityUnavailable(
                "package_installed", "O nome do pacote contém caracteres inválidos."
            )
        raiz = self.project_path
        if not raiz:
            return CapabilityUnavailable(
                "package_installed", "Abra um projeto para consultar a venv."
            )
        python = self._python_da_venv(raiz)
        if isinstance(python, CapabilityUnavailable):
            return python
        nome = re.split(r"[<>=!~;\[\s]", package.strip(), maxsplit=1)[0]
        try:
            resultado = subprocess.run(
                [python, "-m", "pip", "show", nome],
                timeout=8,
                check=False,
                **opcoes_processo_sem_console(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return CapabilityUnavailable(
                "package_installed", f"Não foi possível consultar o pip do projeto: {exc}"
            )
        return resultado.returncode == 0

    @staticmethod
    def _python_da_venv(project_path: str) -> str | CapabilityUnavailable:
        try:
            from COMPARTILHADO_.processos.venv_projeto import python_venv_projeto

            python = python_venv_projeto(project_path)
        except (ImportError, OSError, ValueError) as exc:
            return CapabilityUnavailable(
                "project_venv", f"Não foi possível consultar a venv do projeto: {exc}"
            )
        if not python:
            return CapabilityUnavailable(
                "project_venv",
                "A venv do projeto não está disponível; o Python da IDE não será usado.",
            )
        return str(python)

    def install_project_package(
        self,
        package: str,
        *,
        on_finished: Callable[[int, str], object],
    ) -> EditorActionResult:
        if not self._motor_ativo("AMBIENTE_python"):
            return self._indisponivel("install_project_package", "AMBIENTE_python")
        pacote = package.strip()
        if not _PACKAGE_SPEC.fullmatch(pacote):
            return CapabilityUnavailable(
                "install_project_package", "O nome do pacote contém caracteres inválidos."
            )
        raiz = self.project_path
        if not raiz:
            return CapabilityUnavailable(
                "install_project_package", "Abra um projeto antes de instalar pacotes."
            )
        python = self._python_da_venv(raiz)
        if isinstance(python, CapabilityUnavailable):
            return python
        if not self._confirmar_operacao(
            "Confirmar instalação de pacote",
            f"{python} -m pip install {pacote}",
            raiz,
        ):
            return CapabilityUnavailable(
                "install_project_package", "Instalação cancelada pelo usuário."
            )

        from PySide6.QtCore import QProcess

        processo = QProcess(self._window)
        processo.setWorkingDirectory(raiz)
        saida: list[str] = []
        processo.readyReadStandardOutput.connect(
            lambda p=processo: saida.append(
                bytes(p.readAllStandardOutput()).decode("utf-8", errors="replace")
            )
        )
        processo.readyReadStandardError.connect(
            lambda p=processo: saida.append(
                bytes(p.readAllStandardError()).decode("utf-8", errors="replace")
            )
        )

        def terminou(code, _status):
            texto = "".join(saida)
            if code == 0:
                try:
                    util = self._window._motor_loader.carregar_modulo(
                        "AMBIENTE_python", "hen_pacotes_util"
                    )
                    nome, versao = util.extrair_nome_versao(pacote)
                    util.registrar(raiz, nome, versao)
                except Exception as exc:
                    try:
                        from LOG_.log import log
                        log.aviso(
                            "intelligence_host_adapter.py",
                            "install_project_package",
                            f"pacote instalado, mas não registrado: {exc}",
                        )
                    except Exception:
                        pass
            on_finished(int(code), texto)
            if processo in self._processes:
                self._processes.remove(processo)

        processo.finished.connect(terminou)
        processo.start(python, ["-m", "pip", "install", pacote])
        self._processes.append(processo)
        return None

    def open_shared_venv(self, package: str | None = None) -> EditorActionResult:
        if not self._motor_ativo("VENV_HEN"):
            return self._indisponivel("open_shared_venv", "VENV_HEN")
        loader = getattr(self._window, "_motor_loader", None)
        carregar = getattr(loader, "carregar_motor", None)
        if callable(carregar):
            try:
                carregar("VENV_HEN")
            except Exception as exc:
                return CapabilityUnavailable(
                    "open_shared_venv",
                    f"O motor VENV_HEN não pôde ser carregado: {exc}",
                )
        terminais = getattr(self._window, "terminal_tabs", None)
        abrir = getattr(terminais, "abrir_aba_venv_hen", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_shared_venv", "O painel da venv compartilhada não está disponível."
            )
        try:
            abrir()
            terminais.setVisible(True)
            if package:
                self.show_status(
                    f"Use a aba _venv_hen_ para instalar {package}.",
                    7000,
                )
            return None
        except Exception as exc:
            return CapabilityUnavailable(
                "open_shared_venv", f"Não foi possível abrir a venv compartilhada: {exc}"
            )

    def prepare_shared_runtime(
        self, packages: Sequence[tuple[str, str]]
    ) -> EditorActionResult:
        if not self._motor_ativo("VENV_HEN"):
            return self._indisponivel("prepare_shared_runtime", "VENV_HEN")
        host = getattr(self._window, "_shared_venv_host", None)
        obter_caminho = getattr(host, "venv_path", None)
        existe = getattr(host, "venv_exists", None)
        if not callable(obter_caminho) or not callable(existe):
            return CapabilityUnavailable(
                "prepare_shared_runtime",
                "O host da venv compartilhada não está disponível.",
            )
        caminho_venv = obter_caminho()
        if isinstance(caminho_venv, CapabilityUnavailable):
            return caminho_venv
        disponivel = existe()
        if isinstance(disponivel, CapabilityUnavailable):
            return disponivel
        if not disponivel:
            self.open_shared_venv()
            return CapabilityUnavailable(
                "prepare_shared_runtime",
                "Crie a venv compartilhada na aba _venv_hen_ e tente novamente.",
            )

        candidatos = [
            os.path.join(caminho_venv, "Lib", "site-packages"),
            *glob(os.path.join(caminho_venv, "lib", "python*", "site-packages")),
        ]
        site_packages = next((p for p in candidatos if os.path.isdir(p)), None)
        if not site_packages:
            self.open_shared_venv()
            return CapabilityUnavailable(
                "prepare_shared_runtime",
                "A pasta site-packages da venv compartilhada não foi encontrada.",
            )

        importlib.invalidate_caches()
        faltantes: list[str] = []
        for nome_modulo, nome_pip in packages:
            if not importlib.machinery.PathFinder.find_spec(
                nome_modulo, [site_packages]
            ):
                faltantes.append(nome_pip)
                continue
            carregado = sys.modules.get(nome_modulo)
            origem = getattr(carregado, "__file__", None) if carregado else None
            if origem:
                try:
                    if os.path.commonpath((os.path.realpath(site_packages), os.path.realpath(origem))) != os.path.realpath(site_packages):
                        return CapabilityUnavailable(
                            "prepare_shared_runtime",
                            f"{nome_modulo} já foi carregado fora da venv compartilhada; "
                            "reinicie a IDE após instalar os pacotes.",
                        )
                except ValueError:
                    return CapabilityUnavailable(
                        "prepare_shared_runtime",
                        f"{nome_modulo} já foi carregado de outro ambiente.",
                    )

        if faltantes:
            pacote_lista = ", ".join(faltantes)
            resultado = self.open_shared_venv(pacote_lista)
            if isinstance(resultado, CapabilityUnavailable):
                return resultado
            return CapabilityUnavailable(
                "prepare_shared_runtime",
                f"Instale na aba _venv_hen_: {pacote_lista}; depois tente novamente.",
            )

        caminho_normalizado = os.path.realpath(site_packages)
        sys.path[:] = [
            item
            for item in sys.path
            if os.path.realpath(item or os.curdir) != caminho_normalizado
        ]
        sys.path.insert(0, site_packages)
        importlib.invalidate_caches()
        return None

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        barra = getattr(self._window, "statusBar", None)
        if not callable(barra):
            return CapabilityUnavailable(
                "show_status", "A janela não oferece uma barra de status."
            )
        try:
            destino = barra()
            if timeout_ms:
                destino.showMessage(message, timeout_ms)
            else:
                destino.showMessage(message)
            return None
        except (AttributeError, RuntimeError, TypeError) as exc:
            return CapabilityUnavailable(
                "show_status", f"Não foi possível atualizar a barra de status: {exc}"
            )

    def obter_contexto_pagina_ativa(self):
        """A IA só recebe contexto web quando invoca esta capacidade."""
        if not self._motor_ativo("NAVEGADOR"):
            return self._indisponivel(
                "obter_contexto_pagina_ativa", "NAVEGADOR"
            )
        navegador = getattr(self._window, "_navegador_host", None)
        obter = getattr(navegador, "obter_contexto_pagina_ativa", None)
        if not callable(obter):
            return CapabilityUnavailable(
                "obter_contexto_pagina_ativa",
                "O host do NAVEGADOR não está disponível.",
            )
        return obter()

    def encerrar(self) -> None:
        for processo in tuple(self._processes):
            try:
                if processo.state():
                    processo.kill()
                    processo.waitForFinished(1500)
            except (AttributeError, RuntimeError):
                continue
        self._processes.clear()
        encerrar_threads = getattr(self._painel_ia, "encerrar_threads", None)
        if callable(encerrar_threads):
            try:
                encerrar_threads()
            except Exception:
                pass
