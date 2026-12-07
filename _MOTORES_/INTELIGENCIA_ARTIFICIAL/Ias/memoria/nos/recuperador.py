# 📁 _PAINEL_DIREITO_/Ias/memoria/nos/recuperador.py
"""
Nó recuperador — busca semântica FAISS + carrega contexto do projeto.

Responsabilidade única:
    1. Na primeira rodada: carrega resumo do projeto via ias_leitor
       (já existente no módulo IAS).
    2. A cada rodada: busca trechos relevantes no índice FAISS
       usando a última mensagem do usuário como query.

Popula state["contexto_projeto"] e state["contexto_semantico"].
Falha silenciosa em qualquer erro — nunca bloqueia o pipeline.
"""

from __future__ import annotations
from pathlib import Path
from typing import TYPE_CHECKING
from langchain_core.messages import HumanMessage
from LOG_.log import log
if TYPE_CHECKING:
    from ..estado import EstadoHen
# Número de trechos relevantes a trazer do FAISS por rodada.
TOP_K = 5

# Limite de chars do contexto semântico injetado no system prompt.
MAX_CHARS = 3_000

def recuperador(state: "EstadoHen") -> dict:
    """
    Nó recuperador.

    Entrada usada:
        state["messages"]          — extrai última mensagem do usuário
        state["contexto_projeto"]  — vazio na primeira rodada; carregado aqui
        state["raiz_projeto"]      — caminho raiz (str) para ias_leitor + FAISS

    Retorna (apenas campos alterados):
        contexto_projeto   — carregado se ainda vazio
        contexto_semantico — trechos FAISS relevantes para a mensagem atual

    Falha silenciosa: se índice FAISS não existir, retorna contexto vazio.
    """
    alteracoes: dict = {}
    raiz_str = state.get("raiz_projeto", "") or ""

    # ── 1. Carrega contexto_projeto na primeira rodada ─────────────────────
    if not state.get("contexto_projeto"):
        ctx = _carregar_contexto_projeto(raiz_str)
        alteracoes["contexto_projeto"] = ctx
        log.info("memoria/nos/recuperador.py", "recuperador",
                 f"contexto_projeto carregado ({len(ctx)} chars)")

    # ── 2. Busca semântica FAISS ────────────────────────────────────────────
    query = _ultima_mensagem_humana(state["messages"])
    if query and raiz_str:
        ctx_sem = _buscar_faiss(raiz_str, query)
        alteracoes["contexto_semantico"] = ctx_sem[:MAX_CHARS]
        log.info("memoria/nos/recuperador.py", "recuperador",
                 f"contexto_semantico: {len(ctx_sem)} chars para query={query[:50]!r}")
    else:
        alteracoes["contexto_semantico"] = ""

    return alteracoes

def _ultima_mensagem_humana(messages: list) -> str:
    """Retorna o conteúdo da HumanMessage mais recente."""
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):

            return str(msg.content)

    return ""

def _carregar_contexto_projeto(raiz_str: str) -> str:
    """
    Lê resumo do projeto via ias_leitor (já existente no módulo IAS).

    ias_leitor.resumo_para_ia(raiz) retorna uma string com:
      - estrutura de arquivos relevantes
      - conteúdo do resumo.md se existir
    """
    if not raiz_str:

        return ""

    try:
        from ...ferramentas.ias_leitor import resumo_para_ia, ler_projeto
        raiz = Path(raiz_str)
        arquivos = ler_projeto(raiz)

        return resumo_para_ia(arquivos, raiz) or ""

    except ImportError:
        log.info("memoria/nos/recuperador.py", "_carregar_contexto_projeto",
                 "ias_leitor não disponível — contexto_projeto vazio")

        return ""

    except Exception as exc:
        log.erro("memoria/nos/recuperador.py", "_carregar_contexto_projeto", str(exc))

        return ""

def _buscar_faiss(raiz_str: str, query: str) -> str:
    """
    Busca semântica FAISS — falha silenciosa se não instalado.

    Retorna string com os trechos relevantes concatenados,
    separados por linha em branco.
    """
    try:
        from ..vetores.indice import IndiceVetorial
        raiz = Path(raiz_str)
        indice = IndiceVetorial(raiz)
        if not indice.carregar_ou_criar():

            return ""

        resultados = indice.buscar(query, top_k=TOP_K)
        partes = []
        for r in resultados:
            fonte = r.get("fonte", "?")
            texto = r.get("texto", "")
            score = r.get("score", 0.0)
            partes.append(f"[{fonte} | score={score:.2f}]\n{texto}")

        return "\n\n".join(partes)

    except Exception as exc:
        log.info("memoria/nos/recuperador.py", "_buscar_faiss",
                 f"FAISS indisponível: {exc}")

        return ""
