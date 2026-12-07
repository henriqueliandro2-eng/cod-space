"""Ponto de entrada do autocomplete usado pelo Editor Hen.

O gerenciador geral continua implementado em ``CONFIGURA_`` porque ele
também observa o arquivo de configuração compartilhado pela IDE. Este módulo
oferece um caminho estável dentro da organização do editor.
"""

from CONFIGURA_.gerenciador_autocomplete import GerenciadorAutocomplete


def _invalidar_cache_fontes() -> None:
    """Invalida fontes externas; reservado para caches futuros do editor."""


__all__ = ["GerenciadorAutocomplete", "_invalidar_cache_fontes"]
