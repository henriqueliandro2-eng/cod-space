# Agentes de IA — workers que chamam LLMs com papéis específicos.
#
# IAWorker           → agente principal (streaming, papel de respondedor)
# _WorkerBase        → base compartilhada entre agentes secundários
# CriticoWorker      → revisa a resposta antes de chegar ao usuário
# PlanejadorWorker   → gera plano de raciocínio antes da IA principal responder
# HenWorker         → revisor "hen?" — sugere mensagens de acompanhamento
#
# Mixins de PainelIA (extraídos para manter painel_ia.py editável):
# _HandlersMixin     → handlers dos protocolos HEN-* e resolução de [VER:]
# _OrquestradorMixin → pipeline P→R→C→H, GrafoWorker e controle de threads

from .ias_handlers     import _HandlersMixin
from .ias_orquestrador import _OrquestradorMixin

__all__ = ["_HandlersMixin", "_OrquestradorMixin"]
