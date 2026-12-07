"""Adaptador da MainWindow para os serviços do contrato TerminalHost."""

from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult


class LegacyMainWindowTerminalHost:
    """Expõe ao motor TERMINAIS somente serviços explícitos do núcleo."""

    def __init__(self, window: object):
        self._window = window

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

    def python_executable(
        self, project_path: str | None = None
    ) -> str | CapabilityUnavailable:
        """Retorna apenas o Python da venv do projeto; nunca usa o da IDE."""
        caminho = project_path or self.project_path
        if not caminho:
            return CapabilityUnavailable(
                "python_executable", "Abra um projeto para selecionar o Python."
            )
        try:
            from COMPARTILHADO_.processos.venv_projeto import python_venv_projeto

            executavel = python_venv_projeto(caminho)
        except (ImportError, OSError, ValueError) as exc:
            return CapabilityUnavailable(
                "python_executable",
                f"Não foi possível consultar a venv do projeto: {exc}",
            )
        if not executavel:
            return CapabilityUnavailable(
                "python_executable",
                "A venv do projeto não está disponível; o Python da IDE não será usado.",
            )
        return executavel

    def register_installed_packages(
        self, project_path: str, package_specs: list[str]
    ) -> EditorActionResult:
        if not self._motor_ativo("AMBIENTE_python"):
            return self._indisponivel("register_installed_packages", "AMBIENTE_python")
        try:
            from _MOTORES_.AMBIENTE_python.hen_pacotes_util import (
                extrair_nome_versao,
                registrar,
            )

            for spec in package_specs:
                nome, versao = extrair_nome_versao(spec)
                if nome and nome[0].isalpha():
                    registrar(project_path or "", nome, versao)
        except Exception as exc:
            return CapabilityUnavailable(
                "register_installed_packages",
                f"Não foi possível registrar os pacotes instalados: {exc}",
            )
        return None

    def refresh_package_manager(self) -> EditorActionResult:
        if not self._motor_ativo("AMBIENTE_python"):
            return self._indisponivel("refresh_package_manager", "AMBIENTE_python")
        terminais = getattr(self._window, "terminal_tabs", None)
        atualizar = getattr(terminais, "atualizar_aba_pacotes", None)
        if not callable(atualizar):
            return CapabilityUnavailable(
                "refresh_package_manager",
                "O painel de pacotes não pode ser atualizado neste momento.",
            )
        try:
            atualizar()
        except Exception as exc:
            return CapabilityUnavailable(
                "refresh_package_manager",
                f"Não foi possível atualizar o painel de pacotes: {exc}",
            )
        return None

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        obter_barra = getattr(self._window, "statusBar", None)
        if not callable(obter_barra):
            return CapabilityUnavailable(
                "show_status", "A janela não oferece uma barra de status."
            )
        try:
            barra = obter_barra()
            if error:
                from CONFIGURA_.gerenciador_tema import tema_global

                barra.setStyleSheet(
                    f"color: {tema_global().cor('log.erro', '#e06c75')};"
                )
            if timeout_ms:
                barra.showMessage(message, timeout_ms)
            else:
                barra.showMessage(message)
        except (AttributeError, RuntimeError, TypeError) as exc:
            return CapabilityUnavailable(
                "show_status", f"Não foi possível apresentar a mensagem: {exc}"
            )
        return None
