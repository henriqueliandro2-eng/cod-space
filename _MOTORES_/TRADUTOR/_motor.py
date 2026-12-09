"""Motor oficial: preserva a ordem das cinco camadas e o cache LRU."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from ._dados.camada0_pre import (
    _RE_PROMPT_SHELL,
    normalizar_underscores,
    proteger,
)
from ._dados.camada1_frases import FRASES, FRASES_PYDOC
from ._dados.camada2_regex import PADROES
from ._dados.camada3_palavras import PALAVRAS
from ._dados.camada4_pos import (
    corrigir_capitalizacao,
    limpar_artefatos,
    remover_redundancias,
    restaurar,
    traduzir_rotulos_erros,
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

_CONTEXTOS_POR_PERFIL: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "EDITOR",
        (
            "EDITOR",
            "EDITORES/Regua",
            "EDITORES/Tooltip",
            "EDITORES/Lint",
            "EDITORES/Outline",
        ),
    ),
    (
        "TERMINAL_RUN",
        ("TERMINAL_RUN", "TERMINAIS/Run", "AMBIENTE_python"),
    ),
    (
        "TERMINAL_SHELL",
        ("TERMINAL_SHELL", "TERMINAIS/PowerShell", "TERMINAIS"),
    ),
    ("GIT", ("GIT", "GITS", "GITHUB")),
    ("EXECUTAVEL", ("EXECUTAVEL",)),
)

CONTEXTOS_SUPORTADOS: tuple[str, ...] = tuple(
    alias
    for _perfil, aliases in _CONTEXTOS_POR_PERFIL
    for alias in aliases
)

_FRASES_PYDOC_COMPILADAS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(re.escape(en), re.IGNORECASE), pt)
    for en, pt in FRASES_PYDOC
]
_MARCADORES_PYDOC = tuple(
    chave.casefold()
    for chave, _traducao in FRASES_PYDOC
    if chave.casefold().startswith("help on ")
    or chave.casefold().startswith("no documentation found")
    or chave.casefold().startswith("prints the values")
)
_RE_ERRO_ESTRUTURADO = re.compile(
    r"(?im)^\s*(?:Traceback\b|During handling of the above exception\b|"
    r"The above exception was the direct cause\b|File\s+['\"].*,\s*line\s+\d+|"
    r"(?:[A-Z]\w*(?:Error|Warning|Exception|Interrupt|Exit)|"
    r"error|fatal|warning|exception)\s*:)"
)
_DELIMITADOR_LINHA = re.compile(r"(\r\n|\r|\n)")


@lru_cache(maxsize=512)
def _traduzir_str(texto: str, contexto: str | None = None) -> str:
    # C2 precisa ver os dados ainda entre aspas para capturá-los sem traduzi-los.
    eh_pydoc = contexto == "TERMINAL_RUN" and _eh_pydoc(texto)
    for padrao, traducao in _REGEX_CAPTURE:
        texto = padrao.sub(traducao, texto)

    if eh_pydoc:
        texto = _traduzir_fragmentos_pydoc(texto)

    # Protege valores do usuário antes das substituições de frase/palavra.
    texto, cofre = proteger(texto, contexto=contexto)
    texto = normalizar_underscores(texto)
    for padrao, traducao in _FRASES_COMPILADAS:
        texto = padrao.sub(traducao, texto)

    if not eh_pydoc:
        for padrao, traducao in _DICIONARIO_COMPILADO:
            texto = padrao.sub(traducao, texto)

    texto = remover_redundancias(texto)
    texto = traduzir_rotulos_erros(texto)
    texto = corrigir_capitalizacao(texto)
    texto = limpar_artefatos(texto)
    # Restaura por último para que flags, refs, hashes, URLs e caminhos não
    # recebam nem mesmo as correções de capitalização ou espaçamento do C4.
    return restaurar(texto, cofre)


def _eh_pydoc(texto: str) -> bool:
    texto_sem_literais = re.sub(
        r"'[^'\r\n]*'|\"[^\"\r\n]*\"|(`+)[^`\r\n]*\1",
        "",
        texto,
    )
    texto_casefold = texto_sem_literais.casefold()
    if any(marcador in texto_casefold for marcador in _MARCADORES_PYDOC):
        return True
    return bool(
        re.fullmatch(r"\s*return (?:none|true|false)\s*", texto_casefold)
    )


def _traduzir_fragmentos_pydoc(texto: str) -> str:
    partes = _DELIMITADOR_LINHA.split(texto)
    for indice in range(0, len(partes), 2):
        linha = partes[indice]
        if any(delimitador in linha for delimitador in ("'", '"', "`")):
            continue
        for padrao, traducao in _FRASES_PYDOC_COMPILADAS:
            linha = padrao.sub(traducao, linha)
        partes[indice] = linha
    return "".join(partes)


def _normalizar_contexto(contexto: str | None) -> str | None:
    if not isinstance(contexto, str) or not contexto.strip():
        return None

    normalizado = contexto.strip().replace("\\", "/").casefold()
    aliases = sorted(
        (
            (alias.casefold(), perfil)
            for perfil, nomes in _CONTEXTOS_POR_PERFIL
            for alias in nomes
        ),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    for alias, perfil in aliases:
        if (
            normalizado == alias
            or normalizado.startswith(alias + "/")
            or normalizado.startswith(alias + ":")
        ):
            return perfil
    return None


def _traduzir_terminal_shell(texto: str) -> str:
    partes = _DELIMITADOR_LINHA.split(texto)
    for indice in range(0, len(partes), 2):
        linha = partes[indice]
        if linha and not _RE_PROMPT_SHELL.match(linha):
            partes[indice] = _traduzir_str(linha, contexto="TERMINAL_SHELL")
    return "".join(partes)


def traduzir(texto: Any, contexto: str | None = None) -> str:
    """Traduz mensagens conforme o perfil oficial indicado por ``contexto``.

    Contextos desconhecidos mantêm o fluxo legado. TERMINAL_RUN preserva saída
    comum de stdout; TERMINAL_SHELL conserva linhas de prompt e comandos.
    """
    if not texto:
        return str(texto)
    if not traducao_ativa():
        return str(texto)
    texto_str = str(texto)
    perfil = _normalizar_contexto(contexto)

    if perfil == "TERMINAL_RUN":
        if not _RE_ERRO_ESTRUTURADO.search(texto_str) and not _eh_pydoc(texto_str):
            return texto_str
        return _traduzir_str(texto_str, contexto=perfil)
    if perfil == "TERMINAL_SHELL":
        return _traduzir_terminal_shell(texto_str)
    return _traduzir_str(texto_str, contexto=perfil)


__all__ = ["traduzir", "CONTEXTOS_SUPORTADOS"]
