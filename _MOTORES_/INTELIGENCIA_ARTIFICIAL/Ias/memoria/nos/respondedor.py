# 📁 _PAINEL_DIREITO_/Ias/memoria/nos/respondedor.py
"""
Nó respondedor — IA principal. Sempre executado.

Monta o payload completo (system + contextos + histórico),
chama o ProvedorHen para papel "principal" e devolve AIMessage.

Usa provedor_para_papel("principal") de ias_Config.py — mesma
fonte de verdade que o IAWorker atual. Zero duplicação.

Streaming: aceita 'config: RunnableConfig' injetado pelo LangGraph,
repassa ao provedor.stream() para que on_llm_new_token dispare os
callbacks registrados em GrafoWorker (→ Signal chunk_emitido).
"""

from __future__ import annotations
from typing import TYPE_CHECKING
from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from LOG_.log import log
if TYPE_CHECKING:
    from ..estado import EstadoHen
_SYSTEM_BASE = """\
Você é o assistente de programação da IDE hen (Python + PySide6).
Você é técnico, direto e profissional. Este projeto é 100% desktop.
Nunca sugira soluções web, frameworks web ou aplicações mobile.

REGRAS OBRIGATÓRIAS:
- Mostre ANTES e DEPOIS ao entregar código — nunca o arquivo inteiro.
- Marque com [INFORMAÇÃO NÃO CONFIRMADA] qualquer suposição.
- Nunca antecipe implementações sem instrução explícita.
- Nunca use print() — use log.info() / log.erro() / log.ok().
- Todo processamento pesado em QThread — nunca na thread principal.
- Operação autônoma: agir com HEN-* → receber resultado real → continuar.
- Máximo de 8 passos por tarefa.
- Nunca diga que criou/editou antes de o resultado confirmar."""

_TEMPLATE_SYSTEM = """\
{base}

=== CONTEXTO DO PROJETO ===
{contexto_projeto}

=== CONTEXTO SEMÂNTICO RELEVANTE ===
{contexto_semantico}

=== RESUMO DE SESSÕES ANTERIORES ===
{resumo}"""

def respondedor(state: "EstadoHen", config: RunnableConfig = None) -> dict:
    """
    Nó respondedor.

    Parâmetros:
        state  — estado do grafo
        config — injetado pelo LangGraph com os callbacks de GrafoWorker
                 (inclui _EmissorChunk que dispara Signal chunk_emitido)

    Entrada usada:
        state["messages"]            — histórico (inclui plano se planejador rodou)
        state["contexto_projeto"]    — resumo.md + índice
        state["contexto_semantico"]  — trechos FAISS
        state["resumo"]              — consolidação de mensagens antigas

    Retorna:
        messages — AIMessage name="respondedor" com resposta completa
        fase     — "respondendo"
    """
    system_content = _TEMPLATE_SYSTEM.format(
        base=_SYSTEM_BASE,
        contexto_projeto=state.get("contexto_projeto", "") or "",
        contexto_semantico=state.get("contexto_semantico", "") or "",
        resumo=state.get("resumo", "") or "",
    )

    mensagens = list(state["messages"])
    prompt_panel = "\n\n".join(
        str(getattr(msg, "content", "") or "")
        for msg in mensagens
        if isinstance(msg, SystemMessage)
        and str(getattr(msg, "content", "") or "").strip()
    )
    if prompt_panel:
        system_content = (
            prompt_panel
            + "\n\n"
            + system_content
        )
    msgs_para_ia = [SystemMessage(content=system_content)] + [
        msg for msg in mensagens if not isinstance(msg, SystemMessage)
    ]

    log.info("memoria/nos/respondedor.py", "respondedor",
             f"Enviando {len(msgs_para_ia)} msgs para IA principal...")

    provedor = _pegar_provedor("principal")

    # stream() repassa config (com callbacks) ao _stream() do ProvedorHen,
    # que chama run_manager.on_llm_new_token(delta) → _EmissorChunk → Signal.
    conteudo = ""
    stream_kwargs = {"config": config} if config is not None else {}
    try:
        for chunk in provedor.stream(msgs_para_ia, **stream_kwargs):
            conteudo += str(chunk.content or "")
    except Exception as exc:
        if conteudo:
            raise
        log.aviso(
            "memoria/nos/respondedor.py",
            "respondedor",
            f"Streaming falhou sem conteúdo; usando invoke síncrono: {exc}",
        )

    if not conteudo:
        try:
            resposta_sinc = provedor.invoke(msgs_para_ia, **stream_kwargs)
            conteudo = str(resposta_sinc.content or "")
        except Exception as exc:
            raise RuntimeError(
                "A IA não retornou conteúdo no streaming nem na chamada síncrona. "
                "Selecione um modelo específico nas configurações da IA "
                "(em vez de openrouter/free)."
            ) from exc

    if not conteudo:
        raise RuntimeError(
            "A IA retornou conteúdo vazio no streaming e na chamada síncrona. "
            "Selecione um modelo específico nas configurações da IA "
            "(em vez de openrouter/free)."
        )

    log.ok("memoria/nos/respondedor.py", "respondedor",
           f"Resposta recebida ({len(conteudo)} chars)")

    return {

        "fase": "respondendo",
        "messages": [AIMessage(content=conteudo, name="respondedor")],
    }

def _pegar_provedor(papel: str):
    """Retorna ProvedorHen configurado para o papel; fallback para 'principal'."""
    from ...ias_Config import provedor_para_papel
    from ..provedor import ProvedorHen
    cfgs = provedor_para_papel(papel)
    if not cfgs:
        cfgs = provedor_para_papel("principal")
    if not cfgs:

        raise RuntimeError(

            f"Nenhum provedor configurado para papel '{papel}'. "
            "Configure um provedor em Configurações → Provedores."
        )

    return ProvedorHen.de_provedor_hen(cfgs[0])
