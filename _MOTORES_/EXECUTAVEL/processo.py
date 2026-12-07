"""Execução de subprocessos de build sem janelas de console adicionais."""
from __future__ import annotations

import os
from PySide6.QtCore import Signal
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from LOG_.log import log
from _NUCLEO_.contratos import CapabilityUnavailable

_ARQ = "executavel.processo"


class ProcessoThread(_ThreadSegura):
    linha = Signal(str)
    concluido = Signal(int)

    def __init__(self, comando, cwd, parent=None, env=None, host=None):
        super().__init__(parent)
        self._comando = [str(item) for item in comando]
        self._cwd = str(cwd)
        self._env = dict(env) if env is not None else None
        self._host = host
        self._processo = None

    def run(self):
        codigo = 1
        try:
            if self._host is None:
                raise RuntimeError("O host do motor EXECUTAVEL não foi configurado.")
            log.info(
                _ARQ,
                "run",
                f"executando comando={self._comando!r}; cwd={self._cwd!r}",
            )
            processo = self._host.start_process(self._comando, self._cwd, self._env)
            if isinstance(processo, CapabilityUnavailable):
                self.linha.emit(processo.message)
                log.erro(_ARQ, "run", processo.message)
                self.concluido.emit(1)
                return
            self._processo = processo
            if processo.stdout is not None:
                for linha in processo.stdout:
                    texto = linha.rstrip("\r\n")
                    self.linha.emit(texto)
                    if texto:
                        log.info(_ARQ, "run", texto)
            codigo = processo.wait()
        except Exception as exc:
            log.erro(_ARQ, "run", str(exc))
            self.linha.emit(f"Falha ao executar processo: {exc}")
        finally:
            self.concluido.emit(int(codigo))

    def parar(self):
        processo = self._processo
        if processo is not None and processo.poll() is None:
            try:
                processo.terminate()
            except OSError as exc:
                log.aviso(_ARQ, "parar", str(exc))
