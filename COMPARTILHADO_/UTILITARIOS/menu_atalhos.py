"""Registro de rótulos de menu vinculados ao cache de atalhos."""


class RegistroAtalhosMenu:
    """Atualiza o texto de QAction sem instalar atalhos duplicados nela."""

    def __init__(self):
        self._gerenciador = None
        self._acoes: list[tuple[object, str, str, str]] = []
        self._slot_atualizar = self.atualizar

    def registrar(
        self,
        action,
        rotulo_base: str,
        acao_id: str,
        fallback: str = "",
    ):
        """Registra uma ação de menu e devolve o mesmo objeto QAction."""
        if not callable(getattr(action, "setText", None)):
            raise TypeError("action precisa oferecer setText(texto)")

        self._acoes.append((action, rotulo_base, acao_id, fallback))
        if self._gerenciador is not None:
            self._atualizar_acao(self._acoes[-1])
        else:
            action.setText(rotulo_base)
        return action

    def conectar(self, gerenciador) -> None:
        """Conecta ao sinal de recarga e sincroniza os rótulos atuais."""
        if self._gerenciador is gerenciador:
            self.atualizar()
            return

        if self._gerenciador is not None:
            try:
                self._gerenciador.atalhos_recarregados.disconnect(
                    self._slot_atualizar
                )
            except (AttributeError, RuntimeError, TypeError):
                pass

        self._gerenciador = gerenciador
        gerenciador.atalhos_recarregados.connect(self._slot_atualizar)
        self.atualizar()

    def atualizar(self, *_args) -> None:
        """Refaz todos os rótulos com o mapa atual do gerenciador."""
        if self._gerenciador is None:
            return
        for registro in self._acoes:
            self._atualizar_acao(registro)

    def _atualizar_acao(self, registro) -> None:
        action, rotulo_base, acao_id, fallback = registro
        tecla = self._gerenciador.tecla_da_acao(acao_id, fallback)
        texto = f"{rotulo_base}\t{tecla}" if tecla else rotulo_base
        action.setText(texto)
