"""Retém MainWindows ativas e coordena o encerramento do QApplication."""

from __future__ import annotations


_JANELAS_POR_APP: dict[int, list[object]] = {}


def janelas_ativas(app) -> tuple[object, ...]:
    """Retorna as janelas principais ainda registradas para este QApplication."""
    if app is None:
        return ()
    return tuple(_JANELAS_POR_APP.get(id(app), ()))


def registrar_janela(app, janela) -> None:
    """Mantém uma referência forte à janela até seu fechamento/destruição."""
    if app is None or janela is None:
        return

    chave = id(app)
    janelas = _JANELAS_POR_APP.setdefault(chave, [])
    if any(item is janela for item in janelas):
        return

    if not janelas:
        # O primeiro MainWindow desativa a saída automática do Qt. A aplicação
        # será encerrada explicitamente somente depois da última janela principal.
        app.setQuitOnLastWindowClosed(False)

    janelas.append(janela)
    try:
        janela.destroyed.connect(
            lambda *_args, app=app, janela=janela:
                desregistrar_janela(app, janela)
        )
    except (AttributeError, RuntimeError):
        pass


def desregistrar_janela(app, janela) -> tuple[object, ...]:
    """Remove uma janela fechada sem afetar as demais."""
    if app is None:
        return ()

    chave = id(app)
    janelas = _JANELAS_POR_APP.get(chave)
    if janelas is None:
        return ()

    janelas[:] = [item for item in janelas if item is not janela]
    if not janelas:
        _JANELAS_POR_APP.pop(chave, None)
        return ()
    return tuple(janelas)


__all__ = [
    "desregistrar_janela",
    "janelas_ativas",
    "registrar_janela",
]
