# 📁 _PAINEL_DIREITO_/Ias/memoria/estado.py
"""
TypedDict central do grafo hen.

Toda informação que trafega entre os nós passa por EstadoHen.
Nenhum nó lê variáveis globais — tudo via state.
"""

from __future__ import annotations
from typing import Annotated, Literal
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

class EstadoHen(TypedDict):
    """
    Estado completo de uma rodada do grafo.

    Campos gerenciados automaticamente pelo LangGraph:
        messages — add_messages anexa novas mensagens sem sobrescrever.

    Campos gerenciados pelos nós:
        resumo              — consolidação das mensagens antigas
                              (produzido pelo consolidador quando necessário)
        contexto_projeto    — resumo.md + índice de arquivos
                              (carregado pelo recuperador na primeira rodada)
        contexto_semantico  — trechos relevantes trazidos do FAISS
        tokens_estimados    — contagem tiktoken antes de cada envio
        topico_atual        — assunto detectado na última mensagem
        fase                — etapa atual do pipeline
        usar_planejador     — espelha a config "Planer" de ias_Config.py
        usar_critico        — espelha a config "Crítico" de ias_Config.py
        raiz_projeto        — caminho raiz do projeto aberto (str para serialização)
    """

    messages: Annotated[list[BaseMessage], add_messages]

    resumo: str
    contexto_projeto: str
    contexto_semantico: str
    tokens_estimados: int

    topico_atual: str
    fase: Literal["planejando", "respondendo", "revisando", "hen"]

    usar_planejador: bool
    usar_critico: bool
    raiz_projeto: str
