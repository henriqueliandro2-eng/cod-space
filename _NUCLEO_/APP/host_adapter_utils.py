"""Helpers compartilhados pelos adaptadores de serviços da MainWindow."""

from __future__ import annotations

from _NUCLEO_.contratos import CapabilityUnavailable


class MainWindowHostAdapter:
    """Base pequena para consultar capacidades e serviços da janela."""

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

    def _capacidade_motor(
        self, capacidade: str, motor: str
    ) -> CapabilityUnavailable:
        return CapabilityUnavailable(
            capacidade,
            f"O motor {motor} está desativado ou indisponível no perfil ativo.",
        )

    def _cores_tema(self) -> dict[str, str] | CapabilityUnavailable:
        try:
            from CONFIGURA_.gerenciador_tema import tema_global

            tema = getattr(self._window, "_tema", None) or tema_global()
            chaves = {
                "interface.fundo": "#070706",
                "interface.fundo_barra_status": "#1e1e1e",
                "interface.fundo_painel": "#0d0d0d",
                "interface.texto": "#e0e0e0",
                "interface.texto_barra_status": "#c8c8c8",
                "interface.borda": "#1a3a1a",
                "menu_contexto.item_hover": "#2a2a2a",
                "painel_outline.cor_classe": "#bd93f9",
                "editor.erro": "#ff5555",
            }
            return {chave: tema.cor(chave, padrao) for chave, padrao in chaves.items()}
        except Exception as exc:
            return CapabilityUnavailable(
                "get_theme", f"Não foi possível consultar o tema da IDE: {exc}"
            )

    def _mostrar_status(
        self,
        message: str,
        timeout_ms: int = 0,
        error: bool = False,
    ) -> None | CapabilityUnavailable:
        obter_barra = getattr(self._window, "statusBar", None)
        if not callable(obter_barra):
            return CapabilityUnavailable(
                "show_status", "A janela não oferece uma barra de status."
            )
        try:
            barra = obter_barra()
            if error:
                from CONFIGURA_.gerenciador_tema import tema_global

                cor = tema_global().cor("log.erro", "#e06c75")
                barra.setStyleSheet(f"color: {cor};")
            if timeout_ms:
                barra.showMessage(message, timeout_ms)
            else:
                barra.showMessage(message)
        except (AttributeError, RuntimeError, TypeError) as exc:
            return CapabilityUnavailable(
                "show_status", f"Não foi possível apresentar a mensagem: {exc}"
            )
        return None
