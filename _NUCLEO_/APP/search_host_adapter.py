"""Adaptador da MainWindow para os serviços do contrato SearchHost."""

from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult


class LegacyMainWindowSearchHost:
    """Expõe ao motor BUSCAS somente serviços explícitos do núcleo."""

    def __init__(self, window: object):
        self._window = window

    def _motor_ativo(self, nome: str) -> bool:
        loader = getattr(self._window, "_motor_loader", None)
        consultar = getattr(loader, "motor_ativo", None)
        if not callable(consultar):
            return True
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

    def open_file(
        self, path: str, line: int | None = None, column: int | None = None
    ) -> EditorActionResult:
        if not self._motor_ativo("EDITORES"):
            return self._indisponivel("open_file", "EDITORES")
        if not path:
            return CapabilityUnavailable("open_file", "O caminho do arquivo está vazio.")

        try:
            if line is not None:
                navegar = getattr(self._window, "_ao_navegar_outline", None)
                if callable(navegar):
                    navegar(path, line)
                    return None
            abrir = getattr(self._window, "abrir_arquivo", None)
            if not callable(abrir):
                return CapabilityUnavailable(
                    "open_file", "A janela não oferece abertura de arquivos."
                )
            abrir(path)
        except Exception as exc:
            return CapabilityUnavailable(
                "open_file", f"Não foi possível abrir {path!r}: {exc}"
            )
        return None

    def get_theme(self):
        try:
            from CONFIGURA_.gerenciador_tema import tema_global

            dados = tema_global().dados()
        except Exception as exc:
            return CapabilityUnavailable(
                "get_theme", f"O tema atual não está disponível: {exc}"
            )
        return dados

    def show_status(
        self, message: str, timeout_ms: int = 0
    ) -> EditorActionResult:
        obter_barra = getattr(self._window, "statusBar", None)
        if not callable(obter_barra):
            return CapabilityUnavailable(
                "show_status", "A janela não oferece uma barra de status."
            )
        try:
            barra = obter_barra()
            if timeout_ms:
                barra.showMessage(message, timeout_ms)
            else:
                barra.showMessage(message)
        except (AttributeError, RuntimeError, TypeError) as exc:
            return CapabilityUnavailable(
                "show_status", f"Não foi possível apresentar a mensagem: {exc}"
            )
        return None

    def execute_command(self, command: str) -> EditorActionResult:
        window = self._window
        comandos_editor = {
            "save",
            "new_file",
            "open_file",
            "close_tab",
            "run_file",
            "increase_font",
            "decrease_font",
            "undo",
            "redo",
            "comment",
            "format",
            "go_to_line",
        }
        if command in comandos_editor and not self._motor_ativo("EDITORES"):
            return self._indisponivel("execute_command", "EDITORES")
        if command in {"run_file", "new_terminal"} and not self._motor_ativo(
            "TERMINAIS"
        ):
            return self._indisponivel("execute_command", "TERMINAIS")
        tabs = getattr(window, "tabs", None)
        tab_index = getattr(tabs, "currentIndex", None)
        tab_close = getattr(tabs, "fechar_aba", None)

        if command == "new_file":
            alvo = getattr(tabs, "add_new_tab", None)
            argumentos = ()
        elif command == "close_tab":
            if not callable(tab_index) or not callable(tab_close):
                return CapabilityUnavailable(
                    "execute_command", "O editor não oferece fechamento de abas."
                )
            alvo, argumentos = tab_close, (tab_index(),)
        else:
            metodos = {
                "save": "salvar_arquivo",
                "open_file": "abrir_arquivo",
                "open_project": "abrir_projeto",
                "new_project": "novo_projeto",
                "run_file": "executar_codigo",
                "new_terminal": "novo_terminal",
                "increase_font": "aumentar_fonte",
                "decrease_font": "diminuir_fonte",
                "fullscreen": "alternar_tela_cheia",
                "undo": "desfazer",
                "redo": "refazer",
                "comment": "comentar_linha",
                "format": "formatar_documento",
                "go_to_line": "ir_para_linha_dialogo",
            }
            nome = metodos.get(command)
            if nome is None:
                return CapabilityUnavailable(
                    "execute_command", f"Comando desconhecido: {command!r}."
                )
            alvo = getattr(window, nome, None)
            argumentos = ()

        if not callable(alvo):
            return CapabilityUnavailable(
                "execute_command",
                f"O comando {command!r} não está disponível nesta janela.",
            )
        try:
            alvo(*argumentos)
        except Exception as exc:
            return CapabilityUnavailable(
                "execute_command", f"Falha ao executar {command!r}: {exc}"
            )
        return None
