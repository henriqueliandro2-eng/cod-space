# 📁 _PAINEL_DIREITO_/Ias/memoria/nos/critico.py
"""
Nó crítico — revisa a resposta da IA principal.

Só executa quando state["usar_critico"] == True.
Equivale ao papel "Crítico" (id="critico") em PAPEIS_DISPONIVEIS de ias_Config.py.

Avalia:
  1. Suposições não marcadas com [INFORMAÇÃO NÃO CONFIRMADA]
  2. Sugestões web/mobile (proibido pelas regras do hen)
  3. Antecipações de implementação sem instrução
  4. Código sem ANTES/DEPOIS

ATENÇÃO: não usar 'from __future__ import annotations' aqui.
O LangGraph 1.x chama get_type_hints() nas funções roteadoras;
EstadoHen precisa estar no __globals__ do módulo em runtime.
"""

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
import re
from LOG_.log import log
from ..estado import EstadoHen  # import real — obrigatório para o roteador
PROMPT_CRITICO = """\
Você é o crítico técnico da IDE hen.
Avalie a resposta abaixo com rigor e sem concessões.

RESPOSTA A AVALIAR:
{resposta}

Verifique:
1. Há suposições não marcadas com [INFORMAÇÃO NÃO CONFIRMADA]?
2. A resposta sugere web, mobile ou frameworks não-desktop? (proibido)
3. A resposta antecipa implementação sem instrução explícita? (proibido)
4. Código entregue sem ANTES e DEPOIS? (proibido)

Se correto: responda apenas "OK"
Se há problemas: liste-os numerados e entregue a versão corrigida."""

def critico(state: EstadoHen) -> dict:
    """
    Nó crítico.

    Entrada usada:
        state["messages"]  — a última AIMessage name="respondedor" é avaliada

    Retorna:
        messages — AIMessage name="critico" com avaliação/correção
        fase     — "revisando"
    """
    ultima_resposta = _ultima_ai(state["messages"], nome_preferido="respondedor")
    log.info("memoria/nos/critico.py", "critico",
             f"Avaliando resposta ({len(ultima_resposta)} chars)...")

    if _contem_bloco_ferramenta(ultima_resposta):
        log.ok(
            "memoria/nos/critico.py",
            "critico",
            "Blocos HEN-* detectados — revisão ignorada para preservar execução.",
        )
        return {
            "fase": "revisando",
            "messages": [AIMessage(content="OK", name="critico")],
        }

    msgs = [
        SystemMessage(content=PROMPT_CRITICO.format(resposta=ultima_resposta)),
        HumanMessage(content="Avalie a resposta acima."),
    ]

    provedor = _pegar_provedor("critico")
    resultado = provedor.invoke(msgs)

    avaliacao = AIMessage(
        content=resultado.content,
        name="critico",
    )
    log.ok("memoria/nos/critico.py", "critico",
           f"Avaliação concluída ({len(resultado.content)} chars)")

    return {"fase": "revisando", "messages": [avaliacao]}


def _contem_bloco_ferramenta(resposta: str) -> bool:
    return bool(
        re.search(
            r"\bHEN-(?:CRIAR|EDITAR|PATCH|DELETAR|DEL|LER|LISTAR|"
            r"EXEC|RUN|PWSH|GIT|PIP)\b",
            resposta,
            re.IGNORECASE,
        )
    )

def deve_criticar(state: EstadoHen) -> str:
    """
    Roteador condicional.

    Retorna:
        "critico"  — se usar_critico ativo
        "hen_no"  — caso contrário (vai direto ao >hen!)
    """
    destino = "critico" if state.get("usar_critico", False) else "hen_no"
    log.info("memoria/nos/critico.py", "deve_criticar", f"→ {destino}")

    return destino

def _ultima_ai(messages: list, nome_preferido: str | None = None) -> str:
    """Retorna conteúdo da última AIMessage, preferindo a de nome_preferido."""
    # Tenta primeiro pelo nome preferido
    if nome_preferido:
        for msg in reversed(messages):
            nome = getattr(msg, "name", None)
            if msg.__class__.__name__ == "AIMessage" and nome == nome_preferido:

                return str(msg.content)

    # Fallback: qualquer AIMessage
    for msg in reversed(messages):
        if msg.__class__.__name__ == "AIMessage":

            return str(msg.content)

    return ""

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
