"""Criação e resolução segura da virtualenv de cada projeto."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console


def python_venv_projeto(caminho_projeto: str) -> str:
    """Retorna somente o Python da `.venv` do projeto; nunca usa Python global."""
    if not caminho_projeto:
        return ""
    if os.name == "nt":
        relativo = os.path.join(".venv", "Scripts", "python.exe")
    else:
        relativo = os.path.join(".venv", "bin", "python")
    executavel = os.path.join(caminho_projeto, relativo)
    return executavel if os.path.isfile(executavel) else ""


def python_global_sistema(ambiente_base: dict[str, str] | None = None) -> str:
    """Resolve Python global pelo PATH já limpo, sem usar a venv da IDE."""
    from COMPARTILHADO_.processos.ambiente_python_projeto import (
        limpar_ambiente_python_herdado,
    )

    ambiente = limpar_ambiente_python_herdado(ambiente_base)
    path = ambiente.get("PATH", "")
    prefixo_ide = (
        os.path.normcase(os.path.abspath(sys.prefix))
        if sys.prefix != sys.base_prefix
        else ""
    )

    for nome in ("python", "python3"):
        executavel = shutil.which(nome, path=path)
        if not executavel or not os.path.isfile(executavel):
            continue
        absoluto = os.path.normcase(os.path.abspath(executavel))
        if prefixo_ide and absoluto.startswith(prefixo_ide + os.sep):
            continue
        if any(
            parte.lower() in {".venv", "venv"}
            for parte in os.path.normpath(executavel).split(os.sep)
        ):
            continue
        # O alias da Microsoft Store não é um interpretador utilizável pelo Run.
        if "windowsapps" in absoluto.lower():
            continue
        return executavel

    # Quando a IDE roda dentro da própria venv, base_prefix aponta para o
    # Python global que a criou. Não usamos isso em um executável congelado.
    if not getattr(sys, "frozen", False):
        if os.name == "nt":
            candidatos_base = [os.path.join(sys.base_prefix, "python.exe")]
        else:
            candidatos_base = [
                os.path.join(sys.base_prefix, "bin", "python"),
                os.path.join(sys.base_prefix, "bin", "python3"),
            ]
        for executavel in candidatos_base:
            if not os.path.isfile(executavel):
                continue
            absoluto = os.path.normcase(os.path.abspath(executavel))
            if prefixo_ide and absoluto.startswith(prefixo_ide + os.sep):
                continue
            return executavel
    return ""


def criar_venv_projeto(
    caminho_projeto: str,
    python_base: str,
    timeout: int = 180,
) -> str:
    """Cria a `.venv` com o Python selecionado e retorna seu executável.

    Uma virtualenv válida já existente é preservada. Uma pasta `.venv`
    incompleta/não vazia nunca é apagada nem sobrescrita automaticamente.
    """
    if not caminho_projeto or not os.path.isdir(caminho_projeto):
        raise NotADirectoryError(
            f"A pasta do projeto não existe: {caminho_projeto or '(vazia)'}"
        )
    if not python_base or not os.path.isfile(python_base):
        raise FileNotFoundError(
            f"O Python selecionado não existe ou não é um arquivo: "
            f"{python_base or '(não selecionado)'}"
        )

    existente = python_venv_projeto(caminho_projeto)
    if existente:
        return existente

    pasta_venv = os.path.join(caminho_projeto, ".venv")
    if os.path.exists(pasta_venv) and os.listdir(pasta_venv):
        raise FileExistsError(
            f"A pasta {pasta_venv} já existe, mas não contém um Python válido. "
            "Ela foi preservada para evitar apagar dados."
        )

    try:
        resultado = subprocess.run(
            [python_base, "-m", "venv", pasta_venv],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            **opcoes_processo_sem_console(capturar_saida=True),
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(
            f"A criação da virtualenv excedeu {timeout} segundos."
        ) from exc

    if resultado.returncode != 0:
        detalhe = (resultado.stderr or resultado.stdout or "").strip()
        raise RuntimeError(
            f"O Python selecionado falhou ao criar a virtualenv "
            f"(código {resultado.returncode})."
            + (f"\n{detalhe}" if detalhe else "")
        )

    executavel = python_venv_projeto(caminho_projeto)
    if not executavel:
        raise RuntimeError(
            "O comando terminou sem erro, mas o Python da .venv não apareceu "
            f"no local esperado: {pasta_venv}"
        )
    return executavel
