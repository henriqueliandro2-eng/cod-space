"""Helpers Qt-free for safely delivering asynchronous UI callbacks."""


def executar_callback_qt_seguro(widget, callback, resultado, is_valid) -> bool:
    """Run a callback only while its owning Qt widget is still alive.

    ``is_valid`` is injected so the lifecycle rule can be unit-tested without
    importing Qt. A destroyed C++ wrapper can raise RuntimeError while either
    checking or invoking the callback; that condition is treated as a discarded
    UI update, not as a failed background operation.
    """
    try:
        if widget is not None and not is_valid(widget):
            return False
        callback(resultado)
        return True
    except RuntimeError:
        return False


def formatar_tamanho(tamanho: int) -> str:
    """Formata bytes no mesmo padrão usado pelos painéis Git."""
    tamanho = max(0, int(tamanho or 0))
    if tamanho < 1024:
        return f"{tamanho} B"
    if tamanho < 1024 * 1024:
        return f"{tamanho / 1024:.1f} KB"
    return f"{tamanho / (1024 * 1024):.1f} MB"


def formatar_rotulo_botao_salvar(
    versao: str, tamanho_bytes: int | None = None
) -> str:
    """Build the versioned label shared by the Git save button and its test."""
    versao = str(versao or "").strip()
    if tamanho_bytes is not None and int(tamanho_bytes or 0) > 0:
        tamanho = formatar_tamanho(tamanho_bytes)
        detalhe = " · ".join(parte for parte in (versao, tamanho) if parte)
    else:
        detalhe = versao
    return f"Salvar no Git ({detalhe})" if detalhe else "Salvar no Git"
