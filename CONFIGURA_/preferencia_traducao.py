"""Persistência atômica da preferência global de tradução."""

from __future__ import annotations

import json
import os
import tempfile


def salvar_preferencia_traducao(
    caminho: str | os.PathLike,
    dados: dict,
    ativo: bool,
) -> dict:
    if not isinstance(ativo, bool):
        raise TypeError("traducao_ativa precisa ser bool.")

    caminho = os.fspath(caminho)
    pasta = os.path.dirname(caminho) or "."
    os.makedirs(pasta, exist_ok=True)
    novos_dados = dict(dados) if isinstance(dados, dict) else {}
    novos_dados["traducao_ativa"] = ativo
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=pasta,
            prefix=".configurar-",
            suffix=".tmp",
            delete=False,
        ) as arquivo:
            temporario = arquivo.name
            json.dump(novos_dados, arquivo, ensure_ascii=False, indent=2)
            arquivo.write("\n")
        os.replace(temporario, caminho)
    except Exception:
        if temporario and os.path.exists(temporario):
            os.unlink(temporario)
        raise

    return novos_dados


__all__ = ["salvar_preferencia_traducao"]
