# 📁 COMPARTILHADO_.APPDATA/__init__.py
"""
COMPARTILHADO_.APPDATA — Pacote de gerenciamento do AppData da hen IDE.

Ponto de entrada público:
    from COMPARTILHADO_.APPDATA import appdata          # instância pronta
    from COMPARTILHADO_.APPDATA import GerenciadorAppData  # classe, se necessário
Inicialização (uma vez, no startup da IDE):
    appdata.inicializar()
"""

from COMPARTILHADO_.APPDATA.gerenciador import GerenciadorAppData
appdata: GerenciadorAppData = GerenciadorAppData.instancia()

__all__ = ["GerenciadorAppData", "appdata"]
