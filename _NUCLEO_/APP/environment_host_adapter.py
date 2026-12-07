"""Adaptador da MainWindow para o contrato EnvironmentHost."""

from __future__ import annotations

from typing import Mapping

from _NUCLEO_.APP.host_adapter_utils import MainWindowHostAdapter
from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult


class LegacyMainWindowEnvironmentHost(MainWindowHostAdapter):
    """Expõe ao motor Python serviços do núcleo e capacidades opcionais."""

    @property
    def project_path(self) -> str | None:
        return getattr(self._window, "current_project_path", None) or None

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        return self._cores_tema()

    def set_selected_python(self, executable: str) -> EditorActionResult:
        atualizar = getattr(self._window, "_ao_python_picker_selecionado", None)
        if not callable(atualizar):
            return CapabilityUnavailable(
                "set_selected_python",
                "A janela não oferece atualização do interpretador selecionado.",
            )
        try:
            atualizar(executable)
        except Exception as exc:
            return CapabilityUnavailable(
                "set_selected_python",
                f"Não foi possível atualizar o interpretador selecionado: {exc}",
            )
        return None

    def open_file(self, path: str) -> EditorActionResult:
        if not self._motor_ativo("EDITORES"):
            return self._capacidade_motor("open_file", "EDITORES")
        abrir = getattr(self._window, "abrir_arquivo", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_file", "A janela não oferece abertura de arquivos."
            )
        try:
            abrir(path)
        except Exception as exc:
            return CapabilityUnavailable(
                "open_file", f"Não foi possível abrir o arquivo: {exc}"
            )
        return None

    def open_pip_log(self, title: str):
        if not self._motor_ativo("TERMINAIS"):
            return self._capacidade_motor("open_pip_log", "TERMINAIS")
        terminais = getattr(self._window, "terminal_tabs", None)
        abrir = getattr(terminais, "abrir_aba_pip", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_pip_log", "O painel de terminais não oferece logs de pip."
            )
        try:
            return abrir(title)
        except Exception as exc:
            return CapabilityUnavailable(
                "open_pip_log", f"Não foi possível abrir o log: {exc}"
            )

    def shared_python_executable(self) -> str | CapabilityUnavailable:
        if not self._motor_ativo("VENV_HEN"):
            return self._capacidade_motor(
                "shared_python_executable", "VENV_HEN"
            )
        try:
            from COMPARTILHADO_.APPDATA import appdata

            if not appdata.venv_compartilhada_existe:
                return CapabilityUnavailable(
                    "shared_python_executable",
                    "A venv compartilhada ainda não foi criada.",
                )
            return str(appdata.python_compartilhado)
        except Exception as exc:
            return CapabilityUnavailable(
                "shared_python_executable",
                f"Não foi possível consultar a venv compartilhada: {exc}",
            )

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        return self._mostrar_status(message, timeout_ms, error)
