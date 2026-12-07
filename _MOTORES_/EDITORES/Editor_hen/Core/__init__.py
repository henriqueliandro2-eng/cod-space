"""Componentes fundamentais compartilhados pelo Editor Hen."""

from ._blocos_arquivo_hen import (
    BlocoArquivoHen,
    extrair_blocos,
    nome_do_cabecalho,
    resolver_caminho_arquivo,
)
from .popup_base import PopupBase

__all__ = [
    "BlocoArquivoHen",
    "PopupBase",
    "extrair_blocos",
    "nome_do_cabecalho",
    "resolver_caminho_arquivo",
]
