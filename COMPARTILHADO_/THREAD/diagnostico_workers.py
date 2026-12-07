"""Instrumentação de diagnóstico do ciclo de vida de workers da IDE.

Este módulo é deliberadamente passivo: não altera o ciclo de vida, sinais,
herança ou política de encerramento dos workers. Respeita a preferência
logs.arquivos_ativos: desligado, não cria nem escreve hen_workers.log; ligado,
mantém seu arquivo de diagnóstico separado do logger operacional.
"""
from __future__ import annotations

import json
import os
import threading
import atexit
import weakref
import time
from datetime import datetime
from pathlib import Path

try:
    from CONFIGURA_ import PASTA_LOGS, logs_arquivos_ativos
    LOG_HABILITADO = logs_arquivos_ativos()
except Exception:
    PASTA_LOGS = None
    LOG_HABILITADO = False

_LOCK = threading.RLock()
_CONTADORES: dict[str, int] = {}
_EDITORES: dict[int, int] = {}
_EDITOR_REFS: dict[int, weakref.ReferenceType] = {}
_ATIVOS: dict[str, dict] = {}
_EDITORES_CONECTADOS: set[int] = set()
_FOCO_CONECTADO = False
_EVENTOS_FINAIS = {"FINISHED", "DESTROYED"}
_EVENTOS_FLUSH = {
    "DESTROYED", "REFERENCE_GAP", "TERMINATE",
}
LOG_FLUSH_EVENT_LIMIT = 50
LOG_FLUSH_INTERVAL_SECONDS = 2.0
_EDIT_SAMPLE_INTERVAL = 25
_EDITLOG_STATE: dict[int, dict[str, float | int]] = {}
# Busca de interpretadores ocorre no boot/picker e está fora do escopo deste
# diagnóstico. Só pode ser reativada explicitamente para uma investigação
# separada, sem contaminar o log normal de edição/colagem.
_PYTHON_SEARCH_DIAGNOSTICS = os.environ.get(
    "HEN_DIAG_PYTHON_SEARCH", ""
).strip().lower() in {"1", "true", "yes", "on"}
LOG_HANDLE = None
LOG_EVENTS_SINCE_FLUSH = 0
LOG_LAST_FLUSH_MONOTONIC = 0.0


def _arquivo_log() -> Path | None:
    return Path(PASTA_LOGS) / "hen_workers.log" if PASTA_LOGS else None


def _abrir_log(limpar_sessao: bool = False) -> None:
    """Abre o arquivo somente quando habilitado; reativações preservam histórico."""
    global LOG_HANDLE, LOG_EVENTS_SINCE_FLUSH, LOG_LAST_FLUSH_MONOTONIC
    if not LOG_HABILITADO:
        return
    with _LOCK:
        if not LOG_HABILITADO:
            return
        if LOG_HANDLE is not None and not LOG_HANDLE.closed:
            return
        try:
            caminho = _arquivo_log()
            if caminho is None:
                return
            caminho.parent.mkdir(parents=True, exist_ok=True)
            LOG_HANDLE = caminho.open(
                mode="w" if limpar_sessao else "a",
                encoding="utf-8",
            )
            LOG_EVENTS_SINCE_FLUSH = 0
            LOG_LAST_FLUSH_MONOTONIC = time.monotonic()
        except Exception:
            LOG_HANDLE = None


if LOG_HABILITADO:
    _abrir_log(limpar_sessao=True)


def _fechar_log() -> None:
    """Faz flush e fecha o arquivo de diagnóstico no fim do processo."""
    global LOG_HANDLE
    with _LOCK:
        if LOG_HANDLE is None:
            return
        try:
            LOG_HANDLE.flush()
            LOG_HANDLE.close()
        except Exception:
            pass
        finally:
            LOG_HANDLE = None


atexit.register(_fechar_log)


def configurar_arquivos_ativos(ativo: bool) -> None:
    """Aplica a preferência do logger principal sem criar arquivo quando desligado."""
    global LOG_HABILITADO, LOG_HANDLE, LOG_EVENTS_SINCE_FLUSH
    if not isinstance(ativo, bool):
        ativo = True
    with _LOCK:
        if LOG_HABILITADO == ativo:
            return
        LOG_HABILITADO = ativo
        if not ativo:
            if LOG_HANDLE is not None:
                try:
                    LOG_HANDLE.flush()
                    LOG_HANDLE.close()
                except Exception:
                    pass
                LOG_HANDLE = None
            LOG_EVENTS_SINCE_FLUSH = 0
            return
        # Ao reativar durante a sessão, acrescenta sem truncar o histórico.
        _abrir_log(limpar_sessao=False)


def _seguro(valor, padrao=""):
    try:
        return valor() if callable(valor) else valor
    except Exception:
        return padrao


def _weak_editor(editor):
    """Retorna apenas uma referência fraca ao editor para o contexto do logger."""
    if editor is None:
        return None
    try:
        return weakref.ref(editor)
    except TypeError:
        return None


def weak_editor(editor):
    """Versão pública para módulos instrumentados armazenarem contexto fraco."""
    return _weak_editor(editor)


def _desreferenciar(valor):
    if isinstance(valor, weakref.ReferenceType):
        return _seguro(valor, None)
    return valor


def _editor_info(editor):
    editor = _desreferenciar(editor)
    if editor is None:
        return 0, ""
    caminho = _seguro(lambda: getattr(editor, "file_path", None), "") or ""
    return id(editor), str(caminho)


def _qt_thread_id() -> str:
    try:
        from PySide6.QtCore import QThread
        return str(id(QThread.currentThread()))
    except Exception:
        return ""


def _context(obj=None, editor=None) -> dict:
    if editor is None and obj is not None:
        editor = _seguro(lambda: getattr(obj, "_hen_diag_editor", None))
    editor = _desreferenciar(editor)
    editor_id, arquivo = _editor_info(editor)
    py_id = id(obj) if obj is not None else 0
    return {
        "editor_id": editor_id,
        "arquivo": arquivo,
        "py_id": py_id,
        "qt_thread": _qt_thread_id(),
        "native_thread_id": threading.get_ident(),
    }


def _write(evento: str, component: str, task: str,
           edit_generation: int = 0, obj=None, editor=None,
           flush: bool = False, **extra) -> None:
    global LOG_EVENTS_SINCE_FLUSH, LOG_LAST_FLUSH_MONOTONIC
    if not LOG_HABILITADO:
        return
    dados = {
        "timestamp": datetime.now().isoformat(timespec="milliseconds"),
        "event": evento,
        "component": component,
        "task": task or "-",
        "edit_generation": int(edit_generation or 0),
    }
    dados.update(_context(obj, editor))
    dados.update(extra)
    linha = "[WORKER_DIAG] " + " ".join(
        f"{chave}={json.dumps(valor, ensure_ascii=False, default=str)}"
        for chave, valor in dados.items()
    )
    try:
        with _LOCK:
            if not LOG_HABILITADO:
                return
            if LOG_HANDLE is None or LOG_HANDLE.closed:
                _abrir_log()
            if LOG_HANDLE is not None:
                LOG_HANDLE.write(linha + "\n")
                LOG_EVENTS_SINCE_FLUSH += 1
                agora = time.monotonic()
                periodic_flush = (
                    LOG_EVENTS_SINCE_FLUSH >= LOG_FLUSH_EVENT_LIMIT
                    or agora - LOG_LAST_FLUSH_MONOTONIC
                    >= LOG_FLUSH_INTERVAL_SECONDS
                )
                if flush or periodic_flush:
                    LOG_HANDLE.flush()
                    LOG_EVENTS_SINCE_FLUSH = 0
                    LOG_LAST_FLUSH_MONOTONIC = agora
    except Exception:
        pass


def event(evento: str, component: str, task: str,
          obj=None, editor=None, edit_generation: int | None = None,
          **extra) -> None:
    """Registra um evento padronizado sem deixar exceção escapar."""
    if not LOG_HABILITADO:
        if task and evento in _EVENTOS_FINAIS:
            with _LOCK:
                _ATIVOS.pop(task, None)
        return
    if component == "PYTHON_SEARCH" and not _PYTHON_SEARCH_DIAGNOSTICS:
        return
    if edit_generation is None:
        edit_generation = _seguro(
            lambda: getattr(obj, "_hen_diag_edit_generation", 0), 0
        )
    if evento == "EDIT":
        editor_id = _seguro(
            lambda: int(extra.get("editor_id") or _editor_info(editor)[0]),
            0,
        )
        agora = time.monotonic()
        with _LOCK:
            estado = _EDITLOG_STATE.setdefault(
                editor_id,
                {"last_generation": 0, "last_logged_at": 0.0, "suppressed": 0},
            )
            ultima_geracao = int(estado["last_generation"])
            ultimo_log = float(estado["last_logged_at"])
            suprimidos = int(estado["suppressed"])
            deve_logar = (
                edit_generation == 1
                or edit_generation - ultima_geracao >= _EDIT_SAMPLE_INTERVAL
                or agora - ultimo_log >= 1.0
            )
            if not deve_logar:
                estado["suppressed"] = suprimidos + 1
                return
            estado["last_generation"] = int(edit_generation or 0)
            estado["last_logged_at"] = agora
            estado["suppressed"] = 0
        extra = {
            **extra,
            "sampled": True,
            "suppressed_edits_since_previous_sample": suprimidos,
        }
    _write(
        evento, component, task, edit_generation, obj, editor,
        flush=evento in _EVENTOS_FLUSH, **extra
    )
    if task and evento in _EVENTOS_FINAIS:
        with _LOCK:
            _ATIVOS.pop(task, None)


def new_task(component: str, editor=None, edit_generation: int | None = None) -> str:
    prefixo = {
        "OUTLINE": "OUTLINE",
        "IMPORT": "IMPORT",
        "OUTLINEBUSCA": "OUTLINEBUSCA",
        "DIFF": "DIFF",
        "LINT": "LINT",
        "CORRETOR": "CORRETOR",
        "REINDEX": "REINDEX",
        "AC": "AC",
        "FIND_FILES": "FIND_FILES",
        "INDEX": "INDEX",
        "ANALISE": "ANALISE",
        "VENV": "VENV",
        "CLONE": "CLONE",
        "PYTHON_SEARCH": "PYTHON_SEARCH",
    }.get(component, component.upper())
    with _LOCK:
        _CONTADORES[prefixo] = _CONTADORES.get(prefixo, 0) + 1
        task = f"{prefixo}-{_CONTADORES[prefixo]:04d}"
        if component != "PYTHON_SEARCH" or _PYTHON_SEARCH_DIAGNOSTICS:
            _ATIVOS[task] = {
                "component": component,
                "editor": _weak_editor(editor),
                "editor_id": id(editor) if editor is not None else 0,
                "edit_generation": int(edit_generation or 0),
            }
    event("CREATE", component, task, editor=editor,
          edit_generation=edit_generation or 0)
    return task


def bind(obj, component: str, task: str, editor=None,
         edit_generation: int | None = None) -> str:
    """Associa task e contexto a um objeto Python/Qt."""
    if obj is None:
        return task
    if edit_generation is None:
        edit_generation = _seguro(
            lambda: _ATIVOS.get(task, {}).get("edit_generation", 0), 0
        )
    try:
        obj._hen_diag_task = task
        obj._hen_diag_component = component
        obj._hen_diag_editor = _weak_editor(editor)
        obj._hen_diag_edit_generation = int(edit_generation or 0)
        with _LOCK:
            if task in _ATIVOS:
                _ATIVOS[task]["object"] = _weak_editor(obj)
    except Exception:
        pass
    event("OBJECT_BOUND", component, task, obj=obj, editor=editor,
          edit_generation=edit_generation or 0)
    try:
        destroyed = getattr(obj, "destroyed", None)
        if destroyed is not None and not getattr(obj, "_hen_diag_destroyed_connected", False):
            obj._hen_diag_destroyed_connected = True
            editor_ref = _weak_editor(editor)
            destroyed.connect(
                lambda *_args, o_id=id(obj), c=component, t=task,
                e_ref=editor_ref, e_id=id(editor) if editor is not None else 0,
                g=int(edit_generation or 0):
                _write("DESTROYED", c, t, g, obj=None, editor=e_ref,
                       flush=True, destroyed_py_id=o_id, editor_id=e_id)
            )
    except Exception:
        pass
    return task


def ensure_task(obj, component: str, editor=None,
                edit_generation: int | None = None) -> str:
    """Garante uma tarefa para workers legados ainda sem instrumentação."""
    if obj is None:
        return ""
    task = task_for(obj)
    if task:
        return task
    task = new_task(component, editor, edit_generation)
    return bind(obj, component, task, editor, edit_generation)


def task_for(obj, default_component: str = "WORKER") -> str:
    return str(_seguro(lambda: getattr(obj, "_hen_diag_task", ""), "") or "")


def attach_editor(editor) -> None:
    global _FOCO_CONECTADO
    if editor is None:
        return
    editor_id = id(editor)
    with _LOCK:
        if editor_id in _EDITORES_CONECTADOS:
            return
        _EDITORES_CONECTADOS.add(editor_id)
        _EDITORES.setdefault(editor_id, 0)
        editor_ref = _weak_editor(editor)
        if editor_ref is not None:
            _EDITOR_REFS[editor_id] = editor_ref
    event("EDITOR_CREATED", "EDITOR", f"EDITOR-{editor_id:016x}", obj=editor,
          editor=editor, edit_generation=_EDITORES[editor_id])
    try:
        editor_ref = _weak_editor(editor)
        if editor_ref is None:
            with _LOCK:
                _EDITORES_CONECTADOS.discard(editor_id)
            return
        editor.document().contentsChange.connect(
            lambda _pos, removidos, adicionados, e_ref=editor_ref:
            edit_changed_from_contents_change(
                _desreferenciar(e_ref), removidos, adicionados
            )
        )
        editor.destroyed.connect(
            lambda *_args, e_id=editor_id, e_ref=editor_ref:
            _editor_destroyed(e_id, e_ref)
        )
        if not _FOCO_CONECTADO:
            try:
                from PySide6.QtWidgets import QApplication
                app = QApplication.instance()
                if app is not None:
                    app.focusChanged.connect(_registrar_foco)
                    _FOCO_CONECTADO = True
            except Exception:
                pass
    except Exception:
        pass


def edit_changed(editor) -> int:
    if editor is None:
        return 0
    editor_id = id(editor)
    with _LOCK:
        _EDITORES[editor_id] = _EDITORES.get(editor_id, 0) + 1
        generation = _EDITORES[editor_id]
    event("EDIT", "EDITOR", f"EDITOR-{editor_id:016x}", obj=editor,
          editor=editor, edit_generation=generation)
    return generation


def edit_changed_from_contents_change(
    editor, chars_removed: int, chars_added: int
) -> int | None:
    """Incrementa a geração apenas quando o texto ganha/perde caracteres."""
    if chars_removed > 0 or chars_added > 0:
        return edit_changed(editor)
    return None


def edit_generation(editor) -> int:
    return _EDITORES.get(id(editor), 0) if editor is not None else 0


def reference(action: str, component: str, owner, attr: str,
              before=None, after=None, editor=None, task: str = "",
              **extra) -> None:
    event("REFERENCE_" + action.upper(), component, task or task_for(before),
          obj=owner, editor=editor, before_py_id=id(before) if before else 0,
          after_py_id=id(after) if after else 0, attribute=attr, **extra)


def start_requested(obj, component: str | None = None, task: str = "") -> None:
    component = component or _seguro(lambda: getattr(obj, "_hen_diag_component", "WORKER"), "WORKER")
    task = task or task_for(obj)
    event("START_REQUESTED", component, task, obj=obj)


def result_emitted(obj, component: str | None = None, task: str = "",
                   **extra) -> None:
    component = component or _seguro(lambda: getattr(obj, "_hen_diag_component", "WORKER"), "WORKER")
    task = task or task_for(obj)
    event("RESULT_EMITTED", component, task, obj=obj, **extra)


def thread_started(obj, component: str | None = None, task: str = "") -> None:
    """Registra o pedido efetivo de início de uma QThread."""
    start_requested(obj, component, task)


def thread_finished(obj, component: str | None = None, task: str = "",
                    **extra) -> None:
    """Registra o término observado de uma QThread."""
    component = component or _seguro(
        lambda: getattr(obj, "_hen_diag_component", "THREAD"), "THREAD"
    )
    task = task or task_for(obj)
    event("FINISHED", component, task, obj=obj, **extra)


def active_tasks(editor) -> list[dict]:
    editor = _desreferenciar(editor)
    editor_id = id(editor) if editor is not None else 0
    return active_tasks_by_id(editor_id)


def active_tasks_by_id(editor_id: int) -> list[dict]:
    with _LOCK:
        tarefas = []
        for task, info in _ATIVOS.items():
            if info.get("editor_id", 0) == editor_id:
                tarefas.append({"task": task, "component": info.get("component")})
        return tarefas


def _editor_destroyed(editor_id: int, editor_ref) -> None:
    """Registra destruição sem precisar manter o editor vivo no callback."""
    _write("EDITOR_DESTROYED", "EDITOR", f"EDITOR-{editor_id:016x}",
           _EDITORES.get(editor_id, 0), obj=None, editor=editor_ref,
           active_tasks=active_tasks_by_id(editor_id), editor_id=editor_id)
    with _LOCK:
        _EDITORES_CONECTADOS.discard(editor_id)
        _EDITOR_REFS.pop(editor_id, None)
        _EDITORES.pop(editor_id, None)


def _editor_ancestor(widget):
    """Identifica um editor também quando o foco está em um filho dele."""
    atual = widget
    while atual is not None:
        atual_id = id(atual)
        editor_ref = _EDITOR_REFS.get(atual_id)
        if editor_ref is not None and _desreferenciar(editor_ref) is atual:
            return atual
        atual = _seguro(lambda: atual.parent(), None)
    return None


def _registrar_foco(anterior, novo) -> None:
    antigo_editor = _editor_ancestor(anterior)
    novo_editor = _editor_ancestor(novo)
    if antigo_editor is None and novo_editor is None:
        return
    novo_id = id(novo_editor) if novo_editor is not None else 0
    antigo_id = id(antigo_editor) if antigo_editor is not None else 0
    event("EDITOR_FOCUS", "EDITOR",
          f"EDITOR-{novo_id:016x}" if novo_id else f"EDITOR-{antigo_id:016x}",
          obj=novo_editor or antigo_editor, editor=novo_editor or antigo_editor,
          previous_editor_id=antigo_id, current_editor_id=novo_id)


def check_live_without_reference(owner, attr: str, component: str,
                                 editor=None) -> None:
    """Registra workers vivos quando o dono já zerou a referência principal."""
    try:
        if getattr(owner, attr, object()) is not None:
            return
    except Exception:
        return
    editor_id = id(editor) if editor is not None else 0
    with _LOCK:
        candidatos = [
            (task, info.copy()) for task, info in _ATIVOS.items()
            if info.get("component") == component
            and info.get("editor_id", 0) == editor_id
        ]
    for task, info in candidatos:
        objeto = _desreferenciar(info.get("object"))
        try:
            vivo = bool(objeto is not None and objeto.isRunning())
        except Exception:
            vivo = False
        if vivo:
            event("REFERENCE_GAP", component, task, obj=objeto,
                  editor=editor, owner_py_id=id(owner), attribute=attr,
                  reference_is_none=True)


class _DiagnosticoWorkersCompat:
    """Adapta a API de diagnóstico usada pelo motor de IA às funções do núcleo."""

    def novo_turno(self) -> str:
        with _LOCK:
            _CONTADORES["TURN"] = _CONTADORES.get("TURN", 0) + 1
            return f"TURN-{_CONTADORES['TURN']:04d}"

    def nova_task(self, component: str, **extra) -> str:
        task = new_task(component)
        if extra:
            event("TASK_CONTEXT", component, task, **extra)
        return task

    def bind(
        self,
        task: str,
        obj=None,
        thread=None,
        component: str = "WORKER",
        **extra,
    ) -> str:
        del thread, extra
        return bind(obj, component, task)

    def event(
        self,
        evento: str,
        task: str = "",
        component: str = "WORKER",
        **extra,
    ) -> None:
        event(evento, component, task, **extra)

    def start_requested(
        self,
        task: str,
        component: str | None = None,
        turn_id=None,
        **extra,
    ) -> None:
        event(
            "START_REQUESTED",
            component or "WORKER",
            task,
            turn_id=turn_id,
            **extra,
        )

    def finished(
        self,
        task: str,
        component: str | None = None,
        turn_id=None,
        **extra,
    ) -> None:
        event(
            "FINISHED",
            component or "WORKER",
            task,
            turn_id=turn_id,
            **extra,
        )

    def destroyed(
        self,
        task: str,
        component: str | None = None,
        turn_id=None,
        **extra,
    ) -> None:
        event(
            "DESTROYED",
            component or "WORKER",
            task,
            turn_id=turn_id,
            **extra,
        )

    def run_enter(self, obj, **extra) -> None:
        event(
            "RUN_ENTER",
            _seguro(
                lambda: getattr(obj, "_hen_diag_component", "WORKER"), "WORKER"
            ),
            task_for(obj),
            obj=obj,
            **extra,
        )

    def run_exit(self, obj, **extra) -> None:
        event(
            "RUN_EXIT",
            _seguro(
                lambda: getattr(obj, "_hen_diag_component", "WORKER"), "WORKER"
            ),
            task_for(obj),
            obj=obj,
            **extra,
        )

    def result(self, obj, **extra) -> None:
        result_emitted(obj, **extra)

    def error(self, obj, erro=None, **extra) -> None:
        event(
            "ERROR",
            _seguro(
                lambda: getattr(obj, "_hen_diag_component", "WORKER"), "WORKER"
            ),
            task_for(obj),
            obj=obj,
            error=str(erro) if erro is not None else "",
            **extra,
        )

    def cancel(self, obj, reason: str = "", **extra) -> None:
        event(
            "CANCEL",
            _seguro(
                lambda: getattr(obj, "_hen_diag_component", "WORKER"), "WORKER"
            ),
            task_for(obj),
            obj=obj,
            reason=reason,
            **extra,
        )


# Compatibilidade explícita para os agentes de IA durante a migração.
diagnostico_workers = _DiagnosticoWorkersCompat()
