"""Testes executáveis do tradutor oficial e de suas fachadas compatíveis."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))


def _carregar_arquivo(nome: str, caminho: Path):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Não foi possível carregar o teste: {caminho}")
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def main() -> int:
    arquivos_regressao = (
        "test_traducao_regressao.py",
        "test_traducao_legado.py",
    )
    sucesso = True
    for nome in arquivos_regressao:
        modulo = _carregar_arquivo(
            f"_hen_{nome.removesuffix('.py')}",
            _RAIZ / "tests" / nome,
        )
        sucesso = bool(modulo._rodar()) and sucesso

    modulo_novo = _carregar_arquivo(
        "_hen_test_tradutor_oficial",
        _RAIZ / "tests" / "test_tradutor_oficial.py",
    )
    suite = unittest.defaultTestLoader.loadTestsFromModule(modulo_novo)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if sucesso and resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
