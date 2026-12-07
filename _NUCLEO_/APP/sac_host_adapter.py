"""Adapta serviços da MainWindow ao contrato independente do motor SAC."""

from __future__ import annotations

from typing import Mapping, Sequence

from _NUCLEO_.APP.host_adapter_utils import MainWindowHostAdapter
from _NUCLEO_.contratos import CapabilityUnavailable


class MainWindowSACHost(MainWindowHostAdapter):
    """Fornece ao SAC acesso mediado a recursos opcionais da IDE."""

    @property
    def project_path(self) -> str | None:
        return getattr(self._window, "current_project_path", None)

    def open_file(self, path: str):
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
                "open_file", f"Não foi possível abrir {path}: {exc}"
            )
        return None

    def ao_arquivo_salvo(self, path: str):
        painel = getattr(self._window, "_painel_sac", None)
        notificar = getattr(painel, "ao_arquivo_salvo", None)
        if not callable(notificar):
            return self._capacidade_motor("file_saved", "SAC")
        notificar(path)
        return None

    def notificar_commit(self):
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor("commit_notification", "GITS")
        painel = getattr(self._window, "_painel_sac", None)
        notificar = getattr(painel, "gerar_para_commit", None)
        if not callable(notificar):
            return self._capacidade_motor("commit_notification", "SAC")
        notificar()
        return None

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ):
        return self._mostrar_status(message, timeout_ms, error)

    def obter_provedores_ia(
        self, papel: str = "sac"
    ) -> Sequence[Mapping[str, object]] | CapabilityUnavailable:
        if not self._motor_ativo("INTELIGENCIA_ARTIFICIAL"):
            return self._capacidade_motor("ai_provider", "INTELIGENCIA_ARTIFICIAL")
        try:
            loader = self._window._motor_loader
            modulo = loader.carregar_modulo(
                "INTELIGENCIA_ARTIFICIAL", "Ias.ias_Config"
            )
            obter = modulo.provedor_para_papel
            provedores = obter(papel)
            if not provedores and papel == "sac":
                provedores = obter("nucleo")
            return list(provedores or [])
        except Exception as exc:
            return CapabilityUnavailable(
                "ai_provider", f"Não foi possível consultar provedores de IA: {exc}"
            )

    def abrir_sac_terminal(self, sac: object):
        if not self._motor_ativo("TERMINAIS"):
            return self._capacidade_motor("open_sac_terminal", "TERMINAIS")
        terminal = getattr(self._window, "terminal_tabs", None)
        if terminal is None or not getattr(terminal, "terminal_disponivel", False):
            return self._capacidade_motor("open_sac_terminal", "TERMINAIS")

        for indice in range(terminal.count()):
            widget = terminal.widget(indice)
            if getattr(widget, "objectName", lambda: "")() == "painel_sac_terminal":
                atualizar = getattr(widget, "atualizar", None)
                if callable(atualizar):
                    atualizar()
                terminal.setCurrentIndex(indice)
                terminal.setVisible(True)
                return None

        try:
            modulo = self._window._motor_loader.carregar_modulo(
                "SAC", "painel_sac_terminal"
            )
            from COMPARTILHADO_.UTILITARIOS.icones import icone_tema

            widget = modulo.PainelSACTerminal(sac, parent=terminal)
            widget.setObjectName("painel_sac_terminal")
            indice = terminal.addTab(
                widget, icone_tema("mdi.hexagon"), "SAC"
            )
            terminal.setCurrentIndex(indice)
            terminal.setVisible(True)
            return None
        except Exception as exc:
            return CapabilityUnavailable(
                "open_sac_terminal", f"Não foi possível abrir o painel SAC: {exc}"
            )
