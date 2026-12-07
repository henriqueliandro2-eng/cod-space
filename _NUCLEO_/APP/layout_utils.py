"""Validação de estado persistido para os splitters da MainWindow."""


def tamanhos_splitter_validos(
    tamanhos, quantidade: int, padrao: list[int], minimos: tuple
) -> list[int]:
    """Retorna tamanhos utilizáveis ou os padrões quando o JSON está inválido."""
    try:
        valores = [int(valor) for valor in tamanhos]
    except (TypeError, ValueError, OverflowError):
        return list(padrao)

    if (
        len(valores) != quantidade
        or any(valor < 0 for valor in valores)
        or sum(valores) <= 0
        or any(
            indice < 0
            or indice >= len(valores)
            or valores[indice] < minimo
            for indice, minimo in minimos
        )
    ):
        return list(padrao)
    return valores
