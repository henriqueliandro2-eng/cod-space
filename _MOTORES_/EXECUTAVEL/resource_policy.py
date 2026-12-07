"""Política de confirmação para recursos adicionados manualmente ao bundle."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

LIMITE_RECURSO_BYTES = 50 * 1024 * 1024


def tamanho_item_bytes(caminho: str | Path, limite: int = LIMITE_RECURSO_BYTES) -> int:
    """Calcula tamanho de arquivo ou pasta, parando ao ultrapassar o limite."""
    origem = Path(caminho)
    if origem.is_file():
        return origem.stat().st_size
    if not origem.is_dir():
        return 0

    total = 0
    pendentes = [origem]
    while pendentes and total <= limite:
        pasta = pendentes.pop()
        with os.scandir(pasta) as entradas:
            for entrada in entradas:
                if entrada.is_dir(follow_symlinks=False):
                    pendentes.append(Path(entrada.path))
                elif entrada.is_file(follow_symlinks=False):
                    total += entrada.stat(follow_symlinks=False).st_size
                    if total > limite:
                        return total
    return total


def confirmar_inclusao_manual(
    caminho: str | Path,
    ignorado: bool,
    confirmar: Callable[[list[str], int], bool],
    limite: int = LIMITE_RECURSO_BYTES,
) -> tuple[bool, int]:
    """Pede confirmação somente para itens ignorados ou acima do limite."""
    tamanho = tamanho_item_bytes(caminho, limite=limite)
    motivos = []
    if ignorado:
        motivos.append("coberto por uma regra de ignore")
    if tamanho > limite:
        motivos.append(f"maior que {limite // (1024 * 1024)} MB")
    if not motivos:
        return True, tamanho
    return bool(confirmar(motivos, tamanho)), tamanho
