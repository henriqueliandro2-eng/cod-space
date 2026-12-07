"""Protege os streams padrão em processos GUI iniciados sem console."""
from __future__ import annotations

import os
import sys


def garantir_streams_seguros(modulo_sys=sys, *, worker_com_pipes=False) -> tuple[bool, bool, bool]:
    """Substitui streams ausentes e devolve quais faltavam no início.

    Workers que usam stdin/stdout como protocolo tentam primeiro reabrir os
    descritores herdados. Se o processo não tiver handles válidos, usam
    ``os.devnull`` como fallback em vez de falhar durante o boot.
    """
    ausentes = tuple(
        getattr(modulo_sys, nome, None) is None
        for nome in ("stdout", "stderr", "stdin")
    )
    for nome, faltava, descritor, modo in (
        ("stdout", ausentes[0], 1, "w"),
        ("stderr", ausentes[1], 2, "w"),
        ("stdin", ausentes[2], 0, "r"),
    ):
        if not faltava:
            continue
        stream = None
        if worker_com_pipes:
            try:
                stream = open(
                    descritor,
                    modo,
                    encoding="utf-8",
                    buffering=1,
                    closefd=False,
                )
            except (OSError, ValueError):
                stream = None
        if stream is None:
            stream = open(os.devnull, modo, encoding="utf-8", buffering=1)
        setattr(modulo_sys, nome, stream)
    return ausentes


def habilitar_faulthandler_seguro(modulo_faulthandler, arquivo) -> bool:
    """Ativa o faulthandler somente com um arquivo gravável e válido."""
    if arquivo is None:
        return False
    try:
        arquivo.flush()
        arquivo.fileno()
        modulo_faulthandler.enable(file=arquivo, all_threads=True)
        return True
    except (AttributeError, OSError, RuntimeError, ValueError):
        return False
