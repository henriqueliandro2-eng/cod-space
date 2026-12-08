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
from .c__git_ui_projeto import _projeto as _modulo_projeto
from .git_ui            import PainelGitHub

# Compatibilidade com imports antigos que procuravam GITS._projeto.
sys.modules.setdefault(f"{__name__}._projeto", _modulo_projeto)

__all__ = [
    "config_github",
    "GerenciadorAuth",
    "GerenciadorGit",
    "GitHubAPI",
    "GitUIProjeto",
    "PainelGitHub",
]
