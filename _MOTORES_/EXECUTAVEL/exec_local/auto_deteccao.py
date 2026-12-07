"""Worker em segundo plano para a auto-detecção do executável."""
from __future__ import annotations

from PySide6.QtCore import Signal

from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from LOG_.log import log
from _MOTORES_.EXECUTAVEL.exec_local.analise import executar_auto_deteccao

_ARQ = "executavel.auto_deteccao"


class AutoDeteccaoThread(_ThreadSegura):
    progresso = Signal(str)
    concluido = Signal(dict, str)

    def __init__(
        self,
        caminho_projeto: str,
        requirements_extra=None,
        python_venv: str | None = None,
        parent=None,
        modo: str = "executavel",
    ):
        super().__init__(parent)
        self._caminho_projeto = caminho_projeto
        self._requirements_extra = list(requirements_extra or [])
        self._python_venv = python_venv
        self._modo = modo

    def run(self) -> None:
        try:
            campos = executar_auto_deteccao(
                self._caminho_projeto,
                self._requirements_extra,
                self._python_venv,
                progresso=self.progresso.emit,
                modo=self._modo,
            )
            self.concluido.emit(campos, "")
        except Exception as exc:
            log.erro(_ARQ, "run", str(exc))
            self.concluido.emit({}, str(exc))
