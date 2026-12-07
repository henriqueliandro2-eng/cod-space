"""Prepara processos Python para usarem exclusivamente a virtualenv do projeto."""
from __future__ import annotations

import os
import glob
import sys


_VARIAVEIS_PYTHON_ISOLAMENTO = {
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONUSERBASE",
    "VIRTUAL_ENV",
}


def limpar_ambiente_python_herdado(
    ambiente_base: dict[str, str] | None = None,
) -> dict[str, str]:
    """Remove overrides Python e a pasta Scripts/bin das venvs herdadas."""
    ambiente = dict(os.environ if ambiente_base is None else ambiente_base)
    venvs_pai = []
    for chave in list(ambiente):
        if chave.upper() == "VIRTUAL_ENV":
            valor = ambiente.get(chave)
            if valor:
                venvs_pai.append(valor)
        if chave.upper() in _VARIAVEIS_PYTHON_ISOLAMENTO:
            ambiente.pop(chave, None)

    # sys.prefix detecta a virtualenv ativa da própria IDE mesmo que o
    # lançador não tenha definido VIRTUAL_ENV no ambiente herdado.
    if sys.prefix != sys.base_prefix:
        venvs_pai.append(sys.prefix)

    chave_path = next(
        (chave for chave in ambiente if chave.upper() == "PATH"),
        "PATH",
    )
    path_existente = ambiente.pop(chave_path, "")
    pastas_venv = set()
    for pasta_venv in venvs_pai:
        nome_bin = "Scripts" if os.name == "nt" else "bin"
        pastas_venv.add(
            os.path.normcase(
                os.path.abspath(os.path.join(pasta_venv, nome_bin))
            )
        )
    partes_path = [
        parte
        for parte in path_existente.split(os.pathsep)
        if parte
        and os.path.normcase(os.path.abspath(parte)) not in pastas_venv
    ]
    ambiente["PATH"] = os.pathsep.join(partes_path)
    return ambiente


def _versao_python_venv(caminho_venv: str) -> str:
    """Lê major.minor de pyvenv.cfg; retorna vazio se não houver versão."""
    arquivo = os.path.join(caminho_venv, "pyvenv.cfg")
    try:
        with open(arquivo, encoding="utf-8") as f:
            for linha in f:
                chave, separador, valor = linha.partition("=")
                if separador and chave.strip().lower() == "version":
                    partes = valor.strip().split(".")
                    if len(partes) >= 2:
                        return ".".join(partes[:2])
    except OSError:
        pass
    return ""


def _site_packages_venv(caminho_venv: str, versao: str = "") -> list[str]:
    """Localiza site-packages sem executar o Python da virtualenv."""
    if os.name == "nt":
        candidatos = [os.path.join(caminho_venv, "Lib", "site-packages")]
    else:
        candidatos = sorted(
            glob.glob(os.path.join(caminho_venv, "lib", "python*", "site-packages"))
        )
        if versao:
            esperado = f"python{versao}"
            candidatos = [
                p for p in candidatos
                if os.path.basename(os.path.dirname(p)) == esperado
            ]
    return [os.path.abspath(p) for p in candidatos if os.path.isdir(p)]


def _site_packages_global_compativel(venv_projeto: str) -> list[str]:
    """Retorna pacotes da venv global somente para a mesma versão major.minor."""
    versao_projeto = _versao_python_venv(venv_projeto)
    if not versao_projeto:
        return []

    try:
        from COMPARTILHADO_.APPDATA import appdata

        if not appdata.venv_compartilhada_existe:
            return []
        venv_global = appdata.venv_compartilhada
    except (AttributeError, OSError):
        return []

    if _versao_python_venv(venv_global) != versao_projeto:
        return []
    return _site_packages_venv(venv_global, versao_projeto)


def preparar_ambiente_python_projeto(
    python_exe: str,
    ambiente_base: dict[str, str] | None = None,
) -> dict[str, str]:
    """Prepara o Python da .venv do projeto e os pacotes globais opcionais.

    O executável recebido precisa estar em ``<projeto>/.venv``. Essa venv é
    sempre o interpretador usado para executar o código. Se existir uma
    ``_venv_hen_`` com a mesma versão major.minor do Python, seu site-packages
    é acrescentado depois dos pacotes do projeto como fallback de imports; o
    Python da venv global nunca substitui o interpretador do projeto.
    """
    if not python_exe:
        raise ValueError("O Python da .venv do projeto é obrigatório.")

    ambiente = limpar_ambiente_python_herdado(ambiente_base)

    caminho_python = os.path.abspath(os.path.expanduser(python_exe))
    pasta_bin = os.path.dirname(caminho_python)
    pasta_venv = os.path.dirname(pasta_bin)
    if os.path.basename(pasta_venv).lower() != ".venv":
        raise ValueError(
            "O código do usuário só pode ser executado pelo Python de "
            "<projeto>/.venv."
        )

    path_existente = ambiente.pop("PATH", "")
    ambiente["VIRTUAL_ENV"] = pasta_venv
    ambiente["PATH"] = os.pathsep.join(
        parte for parte in (pasta_bin, path_existente) if parte
    )

    caminhos_python = _site_packages_venv(
        pasta_venv,
        _versao_python_venv(pasta_venv),
    )
    caminhos_python.extend(_site_packages_global_compativel(pasta_venv))
    if caminhos_python:
        ambiente["PYTHONPATH"] = os.pathsep.join(caminhos_python)
    return ambiente
