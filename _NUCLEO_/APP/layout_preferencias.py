"""Leitura e gravação com merge das preferências visuais em layout.json."""

import json
import os


def ler_layout(caminho: str) -> dict:
    """Lê layout.json e valida o formato de objeto usado pela IDE."""
    with open(caminho, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    if not isinstance(dados, dict):
        raise ValueError(f"Formato inválido em {caminho}: esperado objeto JSON")
    return dados


def gravar_layout(
    caminho_saida: str,
    alteracoes: dict,
    caminho_leitura: str | None = None,
) -> dict:
    """Mescla as alterações com o layout existente e grava o objeto completo."""
    dados = {}
    if caminho_leitura and os.path.isfile(caminho_leitura):
        try:
            dados = ler_layout(caminho_leitura)
        except (OSError, ValueError):
            dados = {}

    dados.update(alteracoes)
    os.makedirs(os.path.dirname(os.path.abspath(caminho_saida)), exist_ok=True)
    with open(caminho_saida, "w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo, indent=2)
    return dados
