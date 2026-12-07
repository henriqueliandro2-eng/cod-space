"""Adaptador dos serviços da MainWindow para o contrato GitHost."""

from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult


class LegacyMainWindowGitHost:
    """Expõe ao motor Git apenas os serviços da aplicação de que ele precisa."""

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

    @property
    def project_path(self) -> str | None:
        return getattr(self._window, "current_project_path", None) or None

    def set_staging_mode(self, active: bool) -> EditorActionResult:
        if not self.project_path:
            return CapabilityUnavailable(
                "file_staging",
                "Abra um projeto antes de alterar o staging.",
            )
        arvore = getattr(self._window, "painel_arquivos", None)
        metodo = getattr(
            arvore,
            "entrar_modo_staging" if active else "sair_modo_staging",
            None,
        )
        if not callable(metodo):
            return CapabilityUnavailable(
                "file_staging", "A árvore de arquivos não oferece staging do Git."
            )
        try:
            metodo()
        except Exception as exc:
            return CapabilityUnavailable(
                "file_staging", f"Não foi possível atualizar o staging do Git: {exc}"
            )
        return None

    def open_git_panel(self, widget: object) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return CapabilityUnavailable(
                "open_git_panel",
                "O motor TERMINAIS está desativado ou indisponível no perfil ativo.",
            )

        terminais = getattr(self._window, "terminal_tabs", None)
        if terminais is None or not getattr(terminais, "terminal_disponivel", True):
            return CapabilityUnavailable(
                "open_git_panel", "O painel de terminais não está disponível."
            )
        if widget is None:
            return CapabilityUnavailable(
                "open_git_panel", "O motor Git não forneceu um painel para abrir."
            )

        staging = self.set_staging_mode(True)
        if isinstance(staging, CapabilityUnavailable):
            return staging

        title = "⎇  Git"
        for indice in range(terminais.count()):
            if terminais.tabText(indice) == title:
                terminais.removeTab(indice)
                break

        try:
            widget._is_git_terminal = True
        except (AttributeError, TypeError):
            pass
        indice = terminais.addTab(widget, title)
        terminais.setCurrentIndex(indice)
        terminais.setVisible(True)
        return None
