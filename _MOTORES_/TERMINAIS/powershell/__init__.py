"""Implementação modular do terminal PowerShell com fachada estável."""

from .widget import PowerShellTerminalWidget
from ._shared import *

_BACKEND_EXPORTS = (
    "PtyBackend",
    "TerminalOutputParser",
    "codificar_linha_comando",
    "codificar_tecla_pty",
    "novo_decodificador_utf8",
    "tratar_ctrl_c",
)


def __getattr__(name):
    if name not in _BACKEND_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    from importlib import import_module

    backend = import_module("..pty_backend", __name__)
    valor = getattr(backend, name)
    globals()[name] = valor
    return valor


__all__ = [
    "PowerShellTerminalWidget",
    *[name for name in globals() if not name.startswith("_") and name != "PowerShellTerminalWidget"],
    *_BACKEND_EXPORTS,
]
