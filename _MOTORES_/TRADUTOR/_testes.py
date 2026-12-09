"""Testes executáveis do tradutor oficial e de suas fachadas compatíveis."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))


def main() -> int:
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(_RAIZ / "tests"),
        pattern="test*.py",
        top_level_dir=str(_RAIZ),
    )
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
