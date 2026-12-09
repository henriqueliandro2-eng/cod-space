# 📁 _MOTORES_/Git/__init__.py
"""
Módulo GitHub da hen IDE.
"""
import sys

from .git_config        import config_github
from .git_autentica     import GerenciadorAuth
from .git_gerente       import GerenciadorGit
from .git_api           import GitHubAPI
from .c__git_ui_projeto import GitUIProjeto
from .c__git_ui_projeto import _projeto
from .git_ui            import PainelGitHub

# Compatibilidade com imports antigos que procuravam GITS._projeto.
sys.modules.setdefault("_MOTORES_.GITS._projeto", _projeto)

__all__ = [
    "config_github",
    "GerenciadorAuth",
    "GerenciadorGit",
    "GitHubAPI",
    "GitUIProjeto",
    "_projeto",
    "PainelGitHub",
]
