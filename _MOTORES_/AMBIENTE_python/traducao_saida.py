"""Tradução de mensagens exibidas pelo motor de ambientes Python."""

from typing import Any

from _MOTORES_.TRADUTOR import traduzir


def traduzir_saida_ambiente(texto: Any) -> str:
    """Traduz saída de ambiente Python respeitando a preferência global."""
    return traduzir(str(texto), contexto="AMBIENTE_python")


__all__ = ["traduzir_saida_ambiente"]
