"""Pequenos utilitários usados pelo fluxo de correção rápida."""

from functools import lru_cache
import importlib.util
import os


@lru_cache(maxsize=512)
def modulo_em_venv(nome: str, projeto_path: str | None = None) -> bool:
    """Verifica se um módulo está disponível no ambiente do projeto.

    A função é mantida isolada do widget para que a troca de projeto possa
    limpar o cache sem depender da interface gráfica.
    """
    if not nome:
        return False

    if projeto_path:
        raiz_venv = os.path.join(projeto_path, ".venv")
        candidatos = [
            os.path.join(raiz_venv, "Lib", "site-packages"),
            os.path.join(raiz_venv, "lib"),
        ]
        for caminho in candidatos:
            if os.path.isdir(caminho):
                especificacao = importlib.util.find_spec(nome)
                if especificacao is not None:
                    return True

    return importlib.util.find_spec(nome) is not None


__all__ = ["modulo_em_venv"]