# 📁 _MOTORES_.TERMINAIS/Debug/__init__.py
"""
Pacote do depurador integrado da hen IDE.

Contém:
  cliente_dap.py  — ClienteDAP(QThread): protocolo DAP sobre TCP com debugpy
  painel_debug.py — PainelDebug(QWidget): UI de controle do depurador
"""

from _MOTORES_.TERMINAIS.Debug.cliente_dap  import ClienteDAP
from _MOTORES_.TERMINAIS.Debug.painel_debug import PainelDebug
