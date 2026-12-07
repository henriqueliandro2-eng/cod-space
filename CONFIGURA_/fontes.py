# 📁 CONFIGURA_/fontes.py
"""
Carrega as fontes customizadas hen antes de qualquer widget ser criado.
"""
import os
import sys
from PySide6.QtGui import QFontDatabase
_RAIZ_RECURSOS = getattr(
    sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
_PASTA_FONTES = os.path.join(_RAIZ_RECURSOS, "MIDIAS_", "fontes")

def carregar_fontes():
    """Registra todas as fontes hen no Qt. Chamar após QApplication."""
    carregadas = []
    if not os.path.isdir(_PASTA_FONTES):
        return carregadas

    for arquivo in sorted(os.listdir(_PASTA_FONTES)):
        if not arquivo.lower().endswith(".ttf"):
            continue
        caminho = os.path.join(_PASTA_FONTES, arquivo)
        id_ = QFontDatabase.addApplicationFont(caminho)
        if id_ != -1:
            familias = QFontDatabase.applicationFontFamilies(id_)
            carregadas.extend(familias)

    return carregadas  # retorna os nomes reais registrados pelo Qt
