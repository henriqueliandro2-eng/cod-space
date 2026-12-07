# _MOTORES_.EDITORES/Funcionalidades/validador_imports.py
# ── SHIM DE COMPATIBILIDADE ───────────────────────────────────────────────────
# Este módulo foi movido para:
#   _MOTORES_.EDITORES/Mult_Linguas/Python/validador.py
# Este arquivo existe apenas para não quebrar imports existentes.
# ---------------------------------------------------------------------------
from _MOTORES_.EDITORES.Mult_Linguas.Python.validador import (  # noqa: F401
    ValidadorImports,
    _ThreadValidador,
)

__all__ = ['ValidadorImports', '_ThreadValidador']
