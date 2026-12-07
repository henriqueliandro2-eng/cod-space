from pathlib import Path


_NOMES_ARQUIVO_LICENCA = {
    "license",
    "license.md",
    "license.txt",
    "license.rst",
    "copying",
    "copying.md",
    "copying.txt",
}


def localizar_arquivo_licenca(pasta_projeto: str) -> Path | None:
    """Retorna uma licença já existente na raiz, sem alterar o arquivo."""
    raiz = Path(pasta_projeto)
    if not raiz.is_dir():
        return None

    for caminho in raiz.iterdir():
        if caminho.is_file() and caminho.name.casefold() in _NOMES_ARQUIVO_LICENCA:
            return caminho
    return None


def criar_arquivo_licenca(
    pasta_projeto: str,
    conteudo: str,
) -> tuple[Path, bool]:
    """Cria LICENSE apenas quando nenhum arquivo de licença já existe."""
    raiz = Path(pasta_projeto)
    if not raiz.is_dir():
        raise ValueError(f"A pasta do projeto não existe: {raiz}")
    if not isinstance(conteudo, str) or not conteudo.strip():
        raise ValueError("O texto da licença está vazio ou inválido.")

    existente = localizar_arquivo_licenca(str(raiz))
    if existente:
        return existente, False

    destino = raiz / "LICENSE"
    try:
        with destino.open("x", encoding="utf-8", newline="") as arquivo:
            arquivo.write(conteudo.strip() + "\n")
    except FileExistsError:
        existente = localizar_arquivo_licenca(str(raiz))
        if existente:
            return existente, False
        raise
    except Exception:
        try:
            destino.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return destino, True
