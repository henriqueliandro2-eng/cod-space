"""Fachada pública do motor oficial de tradução offline."""

from ._estado import definir_traducao_ativa, traducao_ativa
from ._motor import traduzir

__all__ = ["traduzir", "traducao_ativa", "definir_traducao_ativa"]
