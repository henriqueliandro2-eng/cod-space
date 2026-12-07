"""Motor SAC — Sistema de Análise e Conhecimento."""

__all__ = ["PainelSAC", "SACProjeto", "PainelSACTerminal"]


def __getattr__(nome):
    if nome == "PainelSAC":
        from .painel_sac import PainelSAC
        return PainelSAC
    if nome == "SACProjeto":
        from .sac_projeto import SACProjeto
        return SACProjeto
    if nome == "PainelSACTerminal":
        from .painel_sac_terminal import PainelSACTerminal
        return PainelSACTerminal
    raise AttributeError(nome)
