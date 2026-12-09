"""Fachada pública do motor oficial de tradução offline."""

from ._estado import definir_traducao_ativa, traducao_ativa
from ._motor import CONTEXTOS_SUPORTADOS, traduzir

__all__ = [
    "traduzir",
    "traducao_ativa",
    "definir_traducao_ativa",
    "CONTEXTOS_SUPORTADOS",
]
