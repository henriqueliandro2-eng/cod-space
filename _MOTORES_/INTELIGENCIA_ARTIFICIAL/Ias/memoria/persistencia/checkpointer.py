# 📁 _PAINEL_DIREITO_/Ias/memoria/persistencia/checkpointer.py
"""
Checkpointer SQLite para o grafo hen.

Usa langgraph.checkpoint.sqlite.SqliteSaver.
Persiste em: <raiz>/.hen/estado.db (WAL mode — mesma convenção do Indexador).

Fornece criar_checkpointer(raiz) como ponto de entrada único.
GrafoWorker chama isso na inicialização e passa o checkpointer ao StateGraph.
"""

from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import Optional
from LOG_.log import log

def criar_checkpointer(raiz: Path):
    """
    Cria e retorna um SqliteSaver para o projeto em raiz.

    O arquivo estado.db fica em <raiz>/.hen/estado.db.
    WAL mode aplicado para não bloquear leituras concorrentes —
    mesma convenção do Indexador SQLite do hen (OBS-05 em _DOC_PROJETO.txt).

    Retorna None com falha silenciosa se langgraph não estiver instalado.

    Uso em grafo.py:
        cp = criar_checkpointer(raiz)
        grafo = criar_grafo(checkpointer=cp)
    """
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        pasta_hen = raiz / ".hen"
        pasta_hen.mkdir(exist_ok=True)
        caminho_db = str(pasta_hen / "estado.db")

        # Aplica WAL antes de passar a conexão ao SqliteSaver
        conn = sqlite3.connect(caminho_db, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.row_factory = sqlite3.Row

        checkpointer = SqliteSaver(conn)
        log.ok("memoria/persistencia/checkpointer.py", "criar_checkpointer",
               f"Checkpoint SQLite em {caminho_db}")

        return checkpointer

    except ImportError:
        log.info("memoria/persistencia/checkpointer.py", "criar_checkpointer",
                 "langgraph não instalado — checkpoint desativado (falha silenciosa)")

        return None

    except Exception as exc:
        log.erro("memoria/persistencia/checkpointer.py", "criar_checkpointer",
                 str(exc))

        return None
