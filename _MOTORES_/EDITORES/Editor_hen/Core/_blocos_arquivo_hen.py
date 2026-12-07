"""Leitura e escrita dos blocos de arquivos do Editor Caderno.

Sintaxe:

    nome_arq*:
        conteúdo do arquivo

O asterisco só é um marcador do documento .hen; ele não faz parte do nome
gravado no disco.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import re


_RE_CABECALHO = re.compile(r"^(?P<nome>.+)\*:\s*$")
_RE_CABECALHO_SEM_DOIS_PONTOS = re.compile(r"^(?P<nome>.+)\*\s*$")


@dataclass(frozen=True)
class BlocoArquivoHen:
    """Um arquivo descrito por um cabeçalho e seu conteúdo indentado."""

    nome: str
    conteudo: str
    linha: int


def nome_do_cabecalho(linha: str, aceitar_sem_dois_pontos: bool = False) -> str | None:
    """Retorna o nome do arquivo se a linha for um cabeçalho válido."""
    if not linha or linha[0] in (" ", "\t"):
        return None

    match = _RE_CABECALHO.match(linha)
    if match is None and aceitar_sem_dois_pontos:
        match = _RE_CABECALHO_SEM_DOIS_PONTOS.match(linha)
    if match is None:
        return None

    nome = match.group("nome").strip()
    return nome or None


def _linha_tem_recuo(linha: str) -> bool:
    return bool(linha) and linha[0] in (" ", "\t")


def _remover_recuo_externo(linha: str) -> str:
    """Remove um nível do recuo usado para colocar o conteúdo sob o cabeçalho."""
    if linha.startswith("\t"):
        return linha[1:]

    espacos = len(linha) - len(linha.lstrip(" "))
    if espacos == 0:
        return linha

    # O editor pode representar Tab como quatro espaços. Para recuos menores,
    # remove somente o recuo disponível; para os maiores, remove um nível.
    return linha[min(espacos, 4):]


def extrair_blocos(texto: str) -> list[BlocoArquivoHen]:
    """Separa os blocos de arquivo existentes no texto do caderno.

    Um bloco termina no próximo cabeçalho ou no primeiro texto não-indentado.
    Linhas vazias entre conteúdo indentado são preservadas.
    """
    linhas = texto.splitlines()
    blocos: list[BlocoArquivoHen] = []
    indice = 0

    while indice < len(linhas):
        nome = nome_do_cabecalho(linhas[indice])
        if nome is None:
            indice += 1
            continue

        conteudo: list[str] = []
        iniciou_conteudo = False
        proximo = indice + 1

        while proximo < len(linhas):
            linha = linhas[proximo]
            if nome_do_cabecalho(linha) is not None:
                break
            if linha and not _linha_tem_recuo(linha):
                break

            if linha or iniciou_conteudo:
                conteudo.append(_remover_recuo_externo(linha))
            if linha:
                iniciou_conteudo = True
            proximo += 1

        while conteudo and conteudo[-1] == "" and not iniciou_conteudo:
            conteudo.pop()

        blocos.append(
            BlocoArquivoHen(
                nome=nome,
                conteudo="\n".join(conteudo),
                linha=indice + 1,
            )
        )
        indice = proximo

    return blocos


def resolver_caminho_arquivo(nome: str, caminho_caderno: str) -> str:
    """Resolve um nome de bloco dentro da pasta do caderno com segurança."""
    nome = nome.strip()
    if not nome or "\x00" in nome:
        raise ValueError("nome de arquivo vazio ou inválido")

    base = os.path.realpath(os.path.dirname(os.path.abspath(caminho_caderno)))
    destino = os.path.realpath(os.path.join(base, nome))
    try:
        dentro_da_pasta = os.path.commonpath((base, destino)) == base
    except ValueError:
        dentro_da_pasta = False
    if not dentro_da_pasta:
        raise ValueError("o arquivo precisa ficar dentro da pasta do caderno")

    return destino