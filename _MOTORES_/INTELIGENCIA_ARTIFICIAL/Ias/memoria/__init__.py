# 📁 _PAINEL_DIREITO_/Ias/memoria/__init__.py
"""
memoria — Motor LangGraph do hen IDE.

Ponto de entrada público:
    from .memoria import EstadoHen, criar_grafo, GrafoWorker
GrafoWorker é um QObject que roda o grafo em QThread separada
e emite sinais de volta para a UI — a camada PySide6 não muda.
"""

from .estado import EstadoHen
from .grafo import criar_grafo, GrafoWorker
__all__ = ["EstadoHen", "criar_grafo", "GrafoWorker"]
