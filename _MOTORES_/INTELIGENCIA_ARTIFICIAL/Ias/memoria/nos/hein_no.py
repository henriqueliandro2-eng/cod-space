# 📁 _PAINEL_DIREITO_/Ias/memoria/nos/hen_no.py
"""
Nó ">hen!" — sempre o último nó do pipeline. Nunca pulado.

Responsabilidade única:
    Analisar a resposta entregue e formular perguntas técnicas precisas
    que o usuário pode enviar de volta à IA.

    Usa o mesmo prompt e lógica do HenWorker existente
    (ias_hen_interrogacao.py), mas integrado ao grafo.
    Usa o papel "hen" de provedor_para_papel() — mesma config.

Saída sempre prefixada com ">hen!" em destaque.
"""

from __future__ import annotations
from typing import TYPE_CHECKING
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from LOG_.log import log
if TYPE_CHECKING:
    from ..estado import EstadoHen
# Label fixo — identidade visual do módulo
LABEL = ">hen!"

# Prompt espelhado do HenWorker (ias_hen_interrogacao.py) para consistência.
# Quando o HenWorker for substituído por este nó, este prompt é a fonte da verdade.
PROMPT_HEn_NO = """\
Você é hen?, um revisor técnico silencioso. Sua única função é analisar a \
resposta da IA e gerar mensagens de acompanhamento que o USUÁRIO vai enviar \
de volta para a IA — escritas diretamente como se o usuário estivesse digitando.

FORMATO OBRIGATÓRIO (copie exatamente, sem alterar os rótulos):

VEREDICTO: correto  ← ou: correto com ressalvas  ← ou: incorreto

PONTOS CRÍTICOS:
- [lacuna ou erro concreto na resposta — máximo 3, deixe vazio se não houver]

SUGESTÕES:
- [texto que o usuário vai enviar para a IA — máximo 4]

════════════════════════════════════════════
REGRA MAIS IMPORTANTE — FORMATO DAS SUGESTÕES
════════════════════════════════════════════
Cada sugestão é uma mensagem que O USUÁRIO vai digitar e enviar para a IA.
Escreva como se você fosse o usuário: fale diretamente com a IA, em 1ª pessoa.

✗ PROIBIDO — falar COM o usuário:
   "Você poderia perguntar sobre erros."

✓ OBRIGATÓRIO — falar PARA a IA, como o usuário:
   "Como você trata FileNotFoundError nessa função?"
   "Me mostra essa mesma função com try/except."

Imagine que sua resposta vai aparecer num painel e o usuário vai \
clicar numa sugestão para enviá-la diretamente à IA."""

# Few-shot idêntico ao HenWorker para manter comportamento consistente
_FEW_SHOT_USER = (
    "PERGUNTA DO USUÁRIO:\n"
    "Cria uma função que salve dados em JSON.\n\n"
    "RESPOSTA DA IA:\n"
    "def salvar_json(dados, arquivo):\n"
    "    import json\n"
    "    with open(arquivo, 'w') as f:\n"
    "        json.dump(dados, f)"
)
_FEW_SHOT_ASSISTANT = (
    "VEREDICTO: correto com ressalvas\n\n"
    "PONTOS CRÍTICOS:\n"
    "- Sem tratamento de erro se o arquivo não puder ser criado\n"
    "- Sem opção de encoding ou indentação configurável\n\n"
    "SUGESTÕES:\n"
    "- Como você trata PermissionError se o disco estiver cheio ou bloqueado?\n"
    "- Adiciona indent=4 pra o JSON ficar legível no arquivo.\n"
    "- E se eu precisar salvar com encoding utf-8 explícito?"
)

def hen_no(state: "EstadoHen") -> dict:
    """
    Nó >hen! — sempre executado, nunca tem roteador condicional.

    Entrada usada:
        state["messages"]  — última mensagem do usuário + última AIMessage
                             (excluindo o próprio hen_no para não auto-questionar)

    Retorna:
        messages — AIMessage name="hen_no" prefixada com ">hen!"
        fase     — "hen"
    """
    ultima_pergunta = _ultima_humana(state["messages"])
    # Prefere a resposta do crítico se existir; senão, pega do respondedor
    ultima_resposta = (
        _ultima_ai(state["messages"], nome_preferido="critico")
        or _ultima_ai(state["messages"], nome_preferido="respondedor")
        or _ultima_ai(state["messages"], nome_preferido=None, excluir="hen_no")
    )

    log.info("memoria/nos/hen_no.py", "hen_no",
             f"Analisando resposta ({len(ultima_resposta)} chars)...")

    msgs = [
        SystemMessage(content=PROMPT_HEN_NO),
        HumanMessage(content=_FEW_SHOT_USER),
        AIMessage(content=_FEW_SHOT_ASSISTANT),
        HumanMessage(
            content=(
                f"PERGUNTA DO USUÁRIO:\n{ultima_pergunta}\n\n"
                f"RESPOSTA DA IA:\n{ultima_resposta}"
            )
        ),
    ]

    provedor = _pegar_provedor("hen")
    resultado = provedor.invoke(msgs)

    conteudo = f"{LABEL}\n{resultado.content}"
    log.ok("memoria/nos/hen_no.py", "hen_no",
           f"{LABEL} concluído ({len(conteudo)} chars)")

    return {

        "fase": "hen",
        "messages": [AIMessage(content=conteudo, name="hen_no")],
    }

def _ultima_humana(messages: list) -> str:
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):

            return str(msg.content)

    return ""

def _ultima_ai( messages: list, nome_preferido: str | None = None, excluir: str | None = None, ) -> str:
    """Retorna conteúdo de uma AIMessage, com filtros opcionais."""
    for msg in reversed(messages):
        nome = getattr(msg, "name", None)
        if msg.__class__.__name__ != "AIMessage":
            continue
        if excluir and nome == excluir:
            continue
        if nome_preferido and nome != nome_preferido:
            continue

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
