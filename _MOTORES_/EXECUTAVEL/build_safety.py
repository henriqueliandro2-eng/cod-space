"""Regras do que o builder deve excluir de executáveis distribuídos."""

_MODULOS_ADMINISTRATIVOS = {"gerador_chaves"}


def eh_gerador_chaves(caminho: str) -> bool:
    """Identifica o script administrativo, incluindo caminhos Windows."""
    nome = str(caminho or "").replace("\\", "/").rsplit("/", 1)[-1]
    return nome.casefold() == "gerador_chaves.py"


def filtrar_imports_administrativos(imports) -> list[str]:
    """Remove importações do gerador de chaves mesmo se configuradas à mão."""
    return sorted({
        nome for valor in (imports or [])
        if (nome := str(valor).strip())
        and nome.rsplit(".", 1)[-1].casefold() not in _MODULOS_ADMINISTRATIVOS
    })
