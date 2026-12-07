"""Adaptador da MainWindow para o contrato SharedVenvHost."""

from __future__ import annotations

from typing import Mapping

from _NUCLEO_.APP.host_adapter_utils import MainWindowHostAdapter
from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult


class LegacyMainWindowSharedVenvHost(MainWindowHostAdapter):
    """Expõe dados da venv compartilhada e serviços do núcleo ao motor."""

    def venv_path(self) -> str | CapabilityUnavailable:
        return self._appdata_value("venv_compartilhada", "venv_path")

    def python_executable(self) -> str | CapabilityUnavailable:
        return self._appdata_value("python_compartilhado", "python_executable")

    def venv_exists(self) -> bool | CapabilityUnavailable:
        if not self._motor_ativo("VENV_HEN"):
            return self._capacidade_motor("venv_exists", "VENV_HEN")
        try:
            from COMPARTILHADO_.APPDATA import appdata

            return bool(appdata.venv_compartilhada_existe)
        except Exception as exc:
            return CapabilityUnavailable(
                "venv_exists", f"Não foi possível consultar a venv compartilhada: {exc}"
            )

    def _appdata_value(self, attribute: str, capability: str):
        if not self._motor_ativo("VENV_HEN"):
            return self._capacidade_motor(capability, "VENV_HEN")
        try:
            from COMPARTILHADO_.APPDATA import appdata

            return str(getattr(appdata, attribute))
        except Exception as exc:
            return CapabilityUnavailable(
                capability, f"Não foi possível consultar a venv compartilhada: {exc}"
            )

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        return self._cores_tema()

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        return self._mostrar_status(message, timeout_ms, error)
