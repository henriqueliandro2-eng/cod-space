"""Opções comuns para subprocessos internos da hen IDE.

Processos auxiliares não devem abrir uma janela de console no Windows.
As opções são criadas a cada chamada porque STARTUPINFO é um objeto de
configuração específico daquela criação de processo.
"""
from __future__ import annotations

import subprocess
import sys


def opcoes_processo_sem_console(
    *,
    capturar_saida: bool = False,
    stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
) -> dict:
    """Retorna stdio explícito e opções sem janela para processos internos.

    ``capturar_saida=True`` deve ser usado junto a ``capture_output=True``.
    Passe ``stdin=None`` para comandos que usam o argumento ``input=`` do
    subprocess.run, pois esse argumento já cria o canal de entrada necessário.
    """
    opcoes = {}
    if stdin is not None:
        opcoes["stdin"] = stdin
    if not capturar_saida:
        opcoes["stdout"] = stdout
        opcoes["stderr"] = stderr

    if sys.platform != "win32":
        return opcoes

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    opcoes.update(
        startupinfo=startupinfo,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return opcoes
