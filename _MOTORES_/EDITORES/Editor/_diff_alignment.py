"""Prepara linhas para as visualizações de diff do editor."""

from difflib import SequenceMatcher


def alinhar_linhas_diff(texto_antes: str, texto_depois: str) -> dict:
    """Produz linhas alinhadas, números de origem e contagens de alteração."""
    antes = texto_antes.splitlines()
    depois = texto_depois.splitlines()

    linhas_antes: list[str] = []
    linhas_depois: list[str] = []
    numeros_antes: list[int | None] = []
    numeros_depois: list[int | None] = []
    alteradas_antes: set[int] = set()
    alteradas_depois: set[int] = set()
    adicionadas = 0
    removidas = 0

    def adicionar_linha(indice_antes=None, indice_depois=None, alterada=False):
        indice_alinhado = len(linhas_antes)
        linhas_antes.append(
            antes[indice_antes] if indice_antes is not None else ""
        )
        linhas_depois.append(
            depois[indice_depois] if indice_depois is not None else ""
        )
        numeros_antes.append(
            indice_antes + 1 if indice_antes is not None else None
        )
        numeros_depois.append(
            indice_depois + 1 if indice_depois is not None else None
        )
        if alterada and indice_antes is not None:
            alteradas_antes.add(indice_alinhado)
        if alterada and indice_depois is not None:
            alteradas_depois.add(indice_alinhado)

    comparador = SequenceMatcher(None, antes, depois, autojunk=False)
    for tipo, a1, a2, d1, d2 in comparador.get_opcodes():
        if tipo == "equal":
            for deslocamento in range(a2 - a1):
                adicionar_linha(a1 + deslocamento, d1 + deslocamento)
        elif tipo == "replace":
            removidas += a2 - a1
            adicionadas += d2 - d1
            total = max(a2 - a1, d2 - d1)
            for deslocamento in range(total):
                indice_antes = a1 + deslocamento if a1 + deslocamento < a2 else None
                indice_depois = d1 + deslocamento if d1 + deslocamento < d2 else None
                adicionar_linha(indice_antes, indice_depois, alterada=True)
        elif tipo == "delete":
            removidas += a2 - a1
            for indice in range(a1, a2):
                adicionar_linha(indice, alterada=True)
        elif tipo == "insert":
            adicionadas += d2 - d1
            for indice in range(d1, d2):
                adicionar_linha(indice_depois=indice, alterada=True)

    # Um documento vazio ainda precisa de uma linha visual para o gutter e
    # para que a comparação vazia-vazia seja exibida corretamente.
    if not linhas_antes:
        adicionar_linha()

    return {
        "linhas_antes": linhas_antes,
        "linhas_depois": linhas_depois,
        "numeros_antes": numeros_antes,
        "numeros_depois": numeros_depois,
        "alteradas_antes": sorted(alteradas_antes),
        "alteradas_depois": sorted(alteradas_depois),
        "adicionadas": adicionadas,
        "removidas": removidas,
    }


def alinhar_linhas_diff_unificado(texto_antes: str, texto_depois: str) -> dict:
    """Monta uma única sequência com contexto, remoções e adições."""
    antes = texto_antes.splitlines()
    depois = texto_depois.splitlines()
    linhas: list[str] = []
    numeros_antes: list[int | None] = []
    numeros_depois: list[int | None] = []
    tipos: list[str] = []
    adicionadas = 0
    removidas = 0

    def adicionar(
        texto: str,
        numero_antes: int | None,
        numero_depois: int | None,
        tipo: str,
    ):
        linhas.append(texto)
        numeros_antes.append(numero_antes)
        numeros_depois.append(numero_depois)
        tipos.append(tipo)

    comparador = SequenceMatcher(None, antes, depois, autojunk=False)
    for tipo, a1, a2, d1, d2 in comparador.get_opcodes():
        if tipo == "equal":
            for deslocamento in range(a2 - a1):
                indice_antes = a1 + deslocamento
                indice_depois = d1 + deslocamento
                adicionar(
                    depois[indice_depois],
                    indice_antes + 1,
                    indice_depois + 1,
                    "igual",
                )
        elif tipo == "replace":
            removidas += a2 - a1
            adicionadas += d2 - d1
            for indice in range(a1, a2):
                adicionar(antes[indice], indice + 1, None, "removida")
            for indice in range(d1, d2):
                adicionar(depois[indice], None, indice + 1, "adicionada")
        elif tipo == "delete":
            removidas += a2 - a1
            for indice in range(a1, a2):
                adicionar(antes[indice], indice + 1, None, "removida")
        elif tipo == "insert":
            adicionadas += d2 - d1
            for indice in range(d1, d2):
                adicionar(depois[indice], None, indice + 1, "adicionada")

    if not linhas:
        adicionar("", None, None, "igual")

    return {
        "linhas": linhas,
        "numeros_antes": numeros_antes,
        "numeros_depois": numeros_depois,
        "tipos": tipos,
        "adicionadas": adicionadas,
        "removidas": removidas,
    }
