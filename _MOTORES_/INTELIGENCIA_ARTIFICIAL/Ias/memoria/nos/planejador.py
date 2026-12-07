# 📁 _PAINEL_DIREITO_/Ias/memoria/nos/planejador.py
"""
Nó planejador — decompõe a tarefa em etapas técnicas numeradas.

Só executa quando state["usar_planejador"] == True.
Equivale ao papel "Planer" (id="planejador") em PAPEIS_DISPONIVEIS de ias_Config.py.

ATENÇÃO: não usar 'from __future__ import annotations' aqui.
O LangGraph 1.x chama get_type_hints() nas funções roteadoras;
EstadoHen precisa estar no __globals__ do módulo em runtime.
"""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from LOG_.log import log
from ..estado import EstadoHen  # import real — obrigatório para o roteador
PROMPT_PLANEJADOR = """\
Você é o planejador da IDE hen. Seu único papel é decompor a tarefa
do usuário em etapas técnicas numeradas, claras e acionáveis.
Responda APENAS com a lista numerada. Sem introdução, sem conclusão.

Contexto do projeto:
{contexto_projeto}

Contexto semântico relevante:
{contexto_semantico}

Resumo de sessões anteriores:
{resumo}"""

def planejador(state: EstadoHen) -> dict:
    """
    Nó planejador.

    Entrada usada:
        state["usar_planejador"]    — roteador garante que só chega aqui se True
        state["messages"]           — última mensagem do usuário
        state["contexto_projeto"]   — resumo.md + índice
        state["contexto_semantico"] — trechos FAISS
        state["resumo"]             — consolidação de mensagens antigas

    Retorna:
        messages — AIMessage name="planejador" com o plano numerado
        fase     — "planejando"
    """
    log.info("memoria/nos/planejador.py", "planejador", "Gerando plano...")

    system_content = PROMPT_PLANEJADOR.format(
        contexto_projeto=state.get("contexto_projeto", "") or "",
        contexto_semantico=state.get("contexto_semantico", "") or "",
        resumo=state.get("resumo", "") or "",
    )

    # Pega última mensagem do usuário para a tarefa
    ultima_humana = ""
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            ultima_humana = str(msg.content)
            break

    msgs = [
        SystemMessage(content=system_content),
        HumanMessage(content=ultima_humana or "Decomponha a tarefa atual."),
    ]

    provedor = _pegar_provedor("planejador")
    resultado = provedor.invoke(msgs)

    plano = AIMessage(
        content=resultado.content,
        name="planejador",
    )
    log.ok("memoria/nos/planejador.py", "planejador",
           f"Plano gerado ({len(resultado.content)} chars)")

    return {"fase": "planejando", "messages": [plano]}

def deve_planejar(state: EstadoHen) -> str:
    """
    Roteador condicional.

    Retorna:
        "planejador"  — se usar_planejador ativo
        "respondedor" — caso contrário
    """
    destino = "planejador" if state.get("usar_planejador", False) else "respondedor"
    log.info("memoria/nos/planejador.py", "deve_planejar", f"→ {destino}")

    return destino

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
