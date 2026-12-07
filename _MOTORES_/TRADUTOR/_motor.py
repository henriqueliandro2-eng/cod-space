"""Motor oficial: preserva a ordem das cinco camadas e o cache LRU."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from ._dados.camada0_pre import normalizar_underscores, proteger
from ._dados.camada1_frases import FRASES
from ._dados.camada2_regex import PADROES
from ._dados.camada3_palavras import PALAVRAS
from ._dados.camada4_pos import (
    corrigir_capitalizacao,
    limpar_artefatos,
    remover_redundancias,
    restaurar,
)
from ._estado import traducao_ativa

_FRASES_COMPILADAS: list[tuple[re.Pattern, str]] = [
    (re.compile(re.escape(en), re.IGNORECASE), pt)
    for en, pt in FRASES
]

_DICIONARIO_COMPILADO: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b" + re.escape(en) + r"\b", re.IGNORECASE), pt)
    for en, pt in PALAVRAS
]

_REGEX_CAPTURE = PADROES


@lru_cache(maxsize=512)
def _traduzir_str(texto: str, contexto: str | None = None) -> str:
    # A ordem é contratual: C0a → C2 → C1 → C0b → C3 → C4.
    texto = normalizar_underscores(texto)
    for padrao, traducao in _REGEX_CAPTURE:
        texto = padrao.sub(traducao, texto)
    for padrao, traducao in _FRASES_COMPILADAS:
        texto = padrao.sub(traducao, texto)
    texto, cofre = proteger(texto, contexto=contexto)
    for padrao, traducao in _DICIONARIO_COMPILADO:
        texto = padrao.sub(traducao, texto)
    texto = remover_redundancias(texto)
    texto = corrigir_capitalizacao(texto)
    texto = limpar_artefatos(texto)
    # Restaura por último para que flags, refs, hashes, URLs e caminhos não
    # recebam nem mesmo as correções de capitalização ou espaçamento do C4.
    return restaurar(texto, cofre)


def traduzir(texto: Any, contexto: str | None = None) -> str:
    """Traduz uma mensagem; ``contexto`` identifica a origem para diagnóstico.

    O contexto habilita proteções específicas para saídas de CLI.
    Quando o usuário desativa a tradução, o texto original é devolvido.
    """
    if not texto:
        return str(texto)
    if not traducao_ativa():
        return str(texto)
    return _traduzir_str(str(texto), contexto=contexto)


__all__ = ["traduzir"]
