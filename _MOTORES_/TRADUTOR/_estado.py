"""Estado global do tradutor, sem dependência de Qt."""

from __future__ import annotations

from threading import RLock

_lock = RLock()
_ativo = True


def traducao_ativa() -> bool:
    """Informa se as próximas mensagens devem ser traduzidas."""
    with _lock:
        return _ativo


def definir_traducao_ativa(ativo: bool) -> None:
    """Altera o estado em memória; a persistência pertence à configuração."""
    if not isinstance(ativo, bool):
        raise TypeError("traducao_ativa precisa ser bool.")
    global _ativo
    with _lock:
        _ativo = ativo
