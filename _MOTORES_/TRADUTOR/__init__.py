"""Motor offline oficial de tradução de mensagens da IDE hen."""

from .tradutor_erros import (
    CONTEXTOS_SUPORTADOS,
    definir_traducao_ativa,
    traduzir,
    traducao_ativa,
)

__all__ = [
    "traduzir",
    "traducao_ativa",
    "definir_traducao_ativa",
    "CONTEXTOS_SUPORTADOS",
]
