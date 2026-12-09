# 📁 _PAINEL_DIREITO_/Ias/memoria/grafo.py
"""
Motor LangGraph do hen IDE.

Fornece:
    criar_grafo(checkpointer=None) → StateGraph compilado
    GrafoWorker(QObject)           → roda o grafo em QThread,
                                     emite sinais de volta para a UI

Integração com painel_ia.py:
    # ANTES (atual):
    self._ia_worker = IAWorker(mensagens, config)
    self._hen_worker = HenWorker(pergunta, resposta, config)

    # DEPOIS (com LangGraph):
    self._grafo_worker = GrafoWorker(state_inicial, raiz, grafo_compilado)
    self._grafo_worker.chunk_emitido.connect(self._on_chunk)
    self._grafo_worker.resposta_completa.connect(self._on_fim)
    self._grafo_worker.hen_pronto.connect(self._on_hen_pronto)
    self._grafo_worker.erro.connect(self._on_erro)
    self._grafo_worker.finalizado.connect(self._thread_grafo.quit)
    self._thread_grafo = QThread()
    self._grafo_worker.moveToThread(self._thread_grafo)
    self._thread_grafo.started.connect(self._grafo_worker.rodar)
    self._thread_grafo.start()

A camada PySide6 (painel_ia.py, ias.py) não muda de interface —
só troca IAWorker + HenWorker por GrafoWorker.
"""

from __future__ import annotations
import os
from pathlib import Path
from typing import Optional, TYPE_CHECKING
from PySide6.QtCore import QObject, Signal
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers
if TYPE_CHECKING:
    from .estado import EstadoHen
# ─────────────────────────────────────────────────────────────────────────────
# Grafo LangGraph
# ─────────────────────────────────────────────────────────────────────────────

# ⚠️  função grande (92 linhas)
def criar_grafo(checkpointer=None):
    """
    Monta e compila o StateGraph do hen.

    Fluxo de nós:
        [START]
            ↓
        recuperador       — carrega contexto_projeto + busca semântica FAISS
            ↓
        consolidador      — se tokens > 70%: comprime; senão: no-op
            ↓
        deve_planejar ────→ planejador (se usar_planejador)
            ↓                   ↓
        respondedor  ←──────────┘
            ↓
        deve_criticar ───→ critico (se usar_critico)
            ↓                  ↓
        hen_no  ←─────────────┘   ← sempre executado
            ↓
        [END]

    O checkpointer (SqliteSaver) salva o estado completo após cada rodada.

    Retorna None com falha silenciosa se langgraph não estiver instalado.
    """
    try:
        from langgraph.graph import StateGraph, START, END
        from .estado import EstadoHen
        from .nos.consolidador import consolidador
        from .nos.recuperador import recuperador
        from .nos.planejador import planejador, deve_planejar
        from .nos.respondedor import respondedor
        from .nos.critico import critico, deve_criticar
        from .nos.hen_no import hen_no
        grafo = StateGraph(EstadoHen)

        # ── Adiciona nós ──────────────────────────────────────────────────────
        grafo.add_node("recuperador",  recuperador)
        grafo.add_node("consolidador", consolidador)
        grafo.add_node("planejador",   planejador)
        grafo.add_node("respondedor",  respondedor)
        grafo.add_node("critico",      critico)
        grafo.add_node("hen_no",      hen_no)

        # ── Arestas fixas ─────────────────────────────────────────────────────
        grafo.add_edge(START, "recuperador")
        grafo.add_edge("recuperador", "consolidador")

        # ── Arestas condicionais ──────────────────────────────────────────────

        # Após consolidador: planejar ou responder diretamente
        grafo.add_conditional_edges(
            "consolidador",
            deve_planejar,
            {"planejador": "planejador", "respondedor": "respondedor"},
        )

        # Planejador sempre vai para respondedor
        grafo.add_edge("planejador", "respondedor")

        # Após respondedor: criticar ou encerrar.
        grafo.add_conditional_edges(
            "respondedor",
            deve_criticar,
            {"critico": "critico", "hen_no": END},
        )

        # A análise hen? é acionada manualmente pela barra lateral.
        grafo.add_edge("critico", END)

        kwargs = {}
        if checkpointer is not None:
            kwargs["checkpointer"] = checkpointer

        compilado = grafo.compile(**kwargs)
        log.ok("memoria/grafo.py", "criar_grafo", "Grafo compilado com sucesso")

        return compilado

    except ImportError:
        log.info("memoria/grafo.py", "criar_grafo",
                 "langgraph não instalado — grafo desativado (falha silenciosa)")

        return None

    except Exception as exc:
        log.erro("memoria/grafo.py", "criar_grafo", str(exc))

        return None

# ─────────────────────────────────────────────────────────────────────────────
# GrafoWorker — QObject para rodar o grafo em QThread
# ─────────────────────────────────────────────────────────────────────────────

class GrafoWorker(QObject):
    """
    Roda o grafo LangGraph em QThread separada.

    Emite sinais compatíveis com os que painel_ia.py já consome:

        chunk_emitido(str)       — trecho da resposta em tempo real
                                   (equivale a IAWorker.resposta_chunk)
        resposta_completa(str)   — resposta completa da IA principal
                                   (equivale a IAWorker.resposta_fim)
        hen_pronto(str)         — análise >hen! concluída
                                   (equivale a HenWorker.analise_pronta)
        erro(str)                — qualquer exceção no pipeline
        finalizado()             — grafo terminou (sucesso ou erro)

    Streaming:
        O nó respondedor chama provedor.stream(msgs, config=config).
        O LangChain propaga o config (com _EmissorChunk) para o modelo,
        que chama on_llm_new_token(delta) → chunk_emitido.emit(delta).
        Ao final do nó, o evento "updates" entrega a mensagem completa
        → resposta_completa.emit(conteudo).

    Parâmetros:
        state_inicial: EstadoHen — estado montado por painel_ia.py
        raiz: Path                — raiz do projeto (para checkpointer + vetores)
        grafo_compilado           — saída de criar_grafo(); pode ser None

    Se grafo_compilado for None (langgraph ausente), emite erro imediatamente.
    """

    chunk_emitido     = Signal(str)
    resposta_completa = Signal(str)
    hen_pronto       = Signal(str)
    planejador_pronto = Signal(str, str)  # (nome_ia, conteudo) — planejador concluiu
    critico_pronto    = Signal(str, str)  # (nome_ia, conteudo) — critico concluiu
    erro              = Signal(str)
    finalizado        = Signal()
    status_atualizado = Signal(str, str)  # (icone, texto) — atualizacao da barra de status

    def __init__(
        self,
        state_inicial: "EstadoHen",
        raiz: Path,
        grafo_compilado=None,
        parent: Optional[QObject] = None,
        compilar_se_necessario: bool = False,
    ):
        super().__init__(parent)
        self._state = state_inicial
        self._raiz = raiz
        self._grafo = grafo_compilado
        self._compilar_se_necessario = compilar_se_necessario
        self._checkpointer = None
        self._sqlite_conn = None
        # Cache flags do state para uso em _processar_evento (sem acesso ao state atualizado)
        self._usar_planejador = bool(state_inicial.get("usar_planejador", False)) if isinstance(state_inicial, dict) else False
        self._usar_critico    = bool(state_inicial.get("usar_critico",    False)) if isinstance(state_inicial, dict) else False
        # Nomes das IAs auxiliares para exibição nos pills do chat
        try:
            from ..ias_Config import provedor_para_papel
            _pl = provedor_para_papel("planejador")
            _cr = provedor_para_papel("critico")
            self._nome_planejador = _pl[0].get("nome", "Planejador") if _pl else "Planejador"
            self._nome_critico    = _cr[0].get("nome", "Crítico")    if _cr else "Crítico"
        except Exception:
            self._nome_planejador = "Planejador"
            self._nome_critico    = "Crítico"

    # ⚠️  função grande (57 linhas)
    def rodar(self):
        """
        Ponto de entrada da QThread — chamado via thread.started.connect(worker.rodar).

        Fluxo:
          1. Cria _EmissorChunk — callback que dispara chunk_emitido para cada token
          2. Passa o callback no config do grafo
          3. Itera stream_mode="updates" — um dict por nó ao completar
          4. _processar_evento() extrai mensagens e emite os sinais corretos
        """
        diagnostico_workers.run_enter(self)
        log.info(
            "memoria/grafo.py",
            "GrafoWorker.rodar",
            "fronteira 01 — entrada real do worker",
        )
        log.info("memoria/grafo.py", "GrafoWorker.rodar", "Iniciando pipeline...")
        self.status_atualizado.emit("mdi.cog", "Preparando...")

        _com_inicializado = False
        if os.name == "nt":
            try:
                import ctypes
                _hr = ctypes.windll.ole32.CoInitializeEx(None, 0)
                _com_inicializado = _hr in (0, 1)  # S_OK / S_FALSE
            except Exception:
                pass

        if self._grafo is None and self._compilar_se_necessario:
            try:
                import sqlite3

                pasta_hen = self._raiz / ".hen" / "ia"
                pasta_hen.mkdir(parents=True, exist_ok=True)
                caminho_db = pasta_hen / "estado.db"
                log.info(
                    "memoria/grafo.py",
                    "GrafoWorker.rodar",
                    f"fronteira 02 — antes de criar conexão SQLite: {caminho_db}",
                )
                # O LangGraph pode finalizar/persistir checkpoints através de
                # uma thread interna diferente da thread que iniciou o worker.
                # A conexão precisa aceitar esse uso; cada GrafoWorker possui
                # sua própria conexão e só existe uma execução ativa por vez.
                try:
                    from langgraph.checkpoint.sqlite import SqliteSaver
                    log.info(
                        "memoria/grafo.py",
                        "GrafoWorker.rodar",
                        "fronteira 03 — antes de criar SqliteSaver",
                    )
                    conn = sqlite3.connect(
                        str(caminho_db),
                        check_same_thread=False,
                        timeout=30.0,
                    )
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA foreign_keys=ON;")
                    self._sqlite_conn = conn
                    self._checkpointer = SqliteSaver(conn)
                    log.info(
                        "memoria/grafo.py",
                        "GrafoWorker.rodar",
                        "fronteira 04 — depois de criar SqliteSaver",
                    )
                except Exception as exc:
                    # SQLite corrompido ou checkpoint indisponível não deve
                    # impedir a IA. Usa memória volátil para esta execução.
                    self._checkpointer = None
                    if self._sqlite_conn is not None:
                        try:
                            self._sqlite_conn.close()
                        except Exception:
                            pass
                        self._sqlite_conn = None
                    try:
                        from langgraph.checkpoint.memory import MemorySaver
                        self._checkpointer = MemorySaver()
                        log.aviso(
                            "memoria/grafo.py",
                            "GrafoWorker.rodar",
                            f"SQLite indisponível; usando MemorySaver: {exc}",
                        )
                    except Exception as memory_exc:
                        log.info(
                            "memoria/grafo.py",
                            "GrafoWorker.rodar",
                            f"MemorySaver indisponível; grafo sem checkpoint: "
                            f"{memory_exc}",
                        )
                    log.info(
                        "memoria/grafo.py",
                        "GrafoWorker.rodar",
                        f"checkpoint indisponível — continuando: {exc}",
                    )
                log.info(
                    "memoria/grafo.py",
                    "GrafoWorker.rodar",
                    "fronteira 05 — antes de criar_grafo",
                )
                self._grafo = criar_grafo(self._checkpointer)
                log.info(
                    "memoria/grafo.py",
                    "GrafoWorker.rodar",
                    f"fronteira 06 — depois de criar_grafo; resultado={'disponível' if self._grafo is not None else 'None'}",
                )
                if self._grafo is None:
                    raise RuntimeError("LangGraph não conseguiu compilar o grafo.")
                log.ok(
                    "memoria/grafo.py",
                    "GrafoWorker.rodar",
                    "Grafo compilado dentro da thread da IA",
                )
            except Exception as exc:
                msg = f"Falha ao preparar o grafo: {exc}"
                log.erro("memoria/grafo.py", "GrafoWorker.rodar", msg)
                self.erro.emit(msg)
                self.finalizado.emit()
                if _com_inicializado:
                    try:
                        import ctypes
                        ctypes.windll.ole32.CoUninitialize()
                    except Exception:
                        pass
                return
            finally:
                if self._grafo is None and self._sqlite_conn is not None:
                    try:
                        self._sqlite_conn.close()
                    except Exception as exc:
                        log.aviso(
                            "memoria/grafo.py",
                            "GrafoWorker.rodar",
                            f"não foi possível fechar SQLite: {exc}",
                        )
                    self._sqlite_conn = None

        if self._grafo is None:
            msg = "Grafo não disponível — langgraph não instalado ou falha na compilação."
            log.erro("memoria/grafo.py", "GrafoWorker.rodar", msg)
            self.erro.emit(msg)
            self.finalizado.emit()
            if _com_inicializado:
                try:
                    import ctypes
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass
            return

        try:
            from langchain_core.callbacks import BaseCallbackHandler

            class _EmissorChunk(BaseCallbackHandler):
                """
                Encaminha on_llm_new_token → Signal chunk_emitido.

                Registrado no config do grafo; o LangChain propaga para
                qualquer chamada de modelo dentro dos nós (via run_manager).
                """
                def __init__(self, emit_fn):
                    self._emit = emit_fn

                def on_llm_new_token(self, token: str, **kwargs) -> None:
                    if token:
                        self._emit(token)

            thread_id = str(id(self._state))
            config = {
                "configurable": {"thread_id": thread_id},
                "callbacks": [_EmissorChunk(self.chunk_emitido.emit)],
            }

            for evento in self._grafo.stream(
                self._state,
                config=config,
                stream_mode="updates",
            ):
                self._processar_evento(evento)

            log.ok("memoria/grafo.py", "GrafoWorker.rodar", "Pipeline concluído")
            diagnostico_workers.result(self, result_kind="graph_complete")

        except Exception as exc:
            diagnostico_workers.error(self, exc)
            log.erro("memoria/grafo.py", "GrafoWorker.rodar", str(exc))
            self.erro.emit(str(exc))
        finally:
            if self._sqlite_conn is not None:
                try:
                    self._sqlite_conn.close()
                except Exception as exc:
                    log.aviso(
                        "memoria/grafo.py",
                        "GrafoWorker.rodar",
                        f"não foi possível fechar SQLite: {exc}",
                    )
                self._sqlite_conn = None
            diagnostico_workers.run_exit(self)
            self.finalizado.emit()
            if _com_inicializado:
                try:
                    import ctypes
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def _processar_evento(self, evento: dict):
        """
        Interpreta os eventos do grafo.stream(stream_mode="updates").

        Cada evento é: {"nome_do_no": {campos_atualizados}}.

        Mapeamento de sinais:
            respondedor → resposta_completa   (texto acumulado pelo nó)
            hen_no     → hen_pronto         (análise >hen!)
            outros nós  → apenas log (recuperador, consolidador, planejador, critico)

        Nota sobre chunk_emitido:
            Os tokens chegam ANTES deste método via _EmissorChunk.on_llm_new_token.
            Aqui apenas emitimos o texto completo final (resposta_completa).
        """
        for nome_no, atualizacoes in evento.items():
            if not isinstance(atualizacoes, dict):
                continue

            diagnostico_workers.event(
                "PIPELINE_STAGE",
                task=getattr(self, "_hen_diag_task", None),
                component="GRAPH",
                turn_id=getattr(self, "_hen_diag_turn_id", None),
                pipeline_stage=nome_no,
            )

            # Atualiza barra de status indicando qual no vem a seguir
            _prox = {
                "recuperador":  ("mdi.head-cog",    "Planejando...")  if self._usar_planejador else ("mdi.robot",       "Respondendo..."),
                "consolidador": ("mdi.head-cog",    "Planejando...")  if self._usar_planejador else ("mdi.robot",       "Respondendo..."),
                "planejador":   ("mdi.robot",       "Respondendo..."),
                "respondedor":  ("mdi.magnify",     "Revisando...")   if self._usar_critico    else ("mdi.help-circle", "Analisando..."),
                "critico":      ("mdi.help-circle", "Analisando..."),
            }.get(nome_no)
            if _prox:
                self.status_atualizado.emit(*_prox)

            msgs = atualizacoes.get("messages", [])
            if not isinstance(msgs, list):
                msgs = [msgs]

            for msg in msgs:
                conteudo = getattr(msg, "content", "") or ""
                nome_msg  = getattr(msg, "name", None)

                if not conteudo:
                    continue

                if nome_no == "respondedor":
                    log.info("memoria/grafo.py", "_processar_evento",
                             f"respondedor concluído ({len(conteudo)} chars)")
                    self.resposta_completa.emit(conteudo)
                    diagnostico_workers.result(
                        self, result_kind="response", node=nome_no, chars=len(conteudo)
                    )

                elif nome_no == "hen_no":
                    log.info("memoria/grafo.py", "_processar_evento",
                             f"hen_no concluído ({len(conteudo)} chars)")
                    self.hen_pronto.emit(conteudo)
                    diagnostico_workers.result(
                        self, result_kind="hen_node", node=nome_no, chars=len(conteudo)
                    )

                elif nome_no == "planejador":
                    log.info("memoria/grafo.py", "_processar_evento",
                             f"planejador concluído ({len(conteudo)} chars)")
                    self.planejador_pronto.emit(self._nome_planejador, conteudo)
                    diagnostico_workers.result(
                        self, result_kind="planner_node", node=nome_no, chars=len(conteudo)
                    )

                elif nome_no == "critico":
                    log.info("memoria/grafo.py", "_processar_evento",
                             f"critico concluído ({len(conteudo)} chars)")
                    self.critico_pronto.emit(self._nome_critico, conteudo)
                    diagnostico_workers.result(
                        self, result_kind="critic_node", node=nome_no, chars=len(conteudo)
                    )

                else:
                    log.info("memoria/grafo.py", "_processar_evento",
                             f"nó '{nome_no}' concluído"
                             + (f" | {len(conteudo)} chars" if conteudo else ""))
