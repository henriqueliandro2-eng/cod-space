"""Predicados puros para escopos especiais de atalhos."""


def _foco_no_navegador(foco):
    atual = foco
    while atual is not None:
        obter_nome = getattr(atual, "objectName", None)
        try:
            nome = obter_nome() if callable(obter_nome) else ""
        except RuntimeError:
            return False
        if nome == "painel_navegador":
            return True
        parent = getattr(atual, "parentWidget", None)
        atual = parent() if callable(parent) else None
    return False


def novo_terminal_deve_estar_habilitado(sequencia, foco):
    """Evita disputar Ctrl+T com a nova aba do navegador integrado."""
    tecla = str(sequencia or "").replace(" ", "").casefold()
    return not (tecla == "ctrl+t" and _foco_no_navegador(foco))
