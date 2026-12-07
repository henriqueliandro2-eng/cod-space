# 📁 _PAINEL_DIREITO_/Ias/memoria/persistencia/__init__.py
"""
persistencia — Checkpoint SQLite para o grafo hen.

O LangGraph usa SqliteSaver para gravar o estado completo
de cada rodada em <raiz>/.hen/estado.db (WAL mode).

Isso substitui o historico_chat.json manual — o estado inteiro
(messages, resumo, contextos, fase) fica versionado no SQLite.
"""
