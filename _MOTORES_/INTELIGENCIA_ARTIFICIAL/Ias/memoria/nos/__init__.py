# 📁 _PAINEL_DIREITO_/Ias/memoria/nos/__init__.py
"""
nos — Pacote com todos os nós do grafo hen.

Contrato de cada nó:
    (state: EstadoHen) -> dict

O dict retornado contém APENAS os campos que o nó alterou.
O LangGraph faz o merge no EstadoHen global automaticamente.

Nós disponíveis:
    consolidador  — comprime histórico quando tokens > 70% do limite
    recuperador   — busca semântica FAISS + carrega contexto do projeto
    planejador    — decompõe tarefa em etapas (opcional, flag usar_planejador)
    respondedor   — IA principal — sempre executado
    critico       — revisa resposta da IA principal (opcional, flag usar_critico)
    hen_no       — ">hen!" — sempre executado, questiona a resposta
"""
