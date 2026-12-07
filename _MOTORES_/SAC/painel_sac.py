"""Compositor visual do motor SAC para o painel inferior da IDE."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QTabWidget

from .painel_configuracoes import PainelConfiguracoesSAC
from .painel_projeto import PainelProjeto
from .sac_projeto import SACProjeto


class PainelSAC(QTabWidget):
    """Apresenta Projeto e Configurações na aba inferior do SAC."""

    def __init__(self, *, host, parent=None):
        super().__init__(parent)
        self._host = host
        self._sac = SACProjeto(self, host=host)
        self._projeto = PainelProjeto(self)
        self._projeto.set_host(host)
        self._projeto.set_sac(self._sac)
        self._configuracoes = PainelConfiguracoesSAC(self)
        self.addTab(self._projeto, "Projeto")
        self.addTab(self._configuracoes, "Configurações")

    def set_projeto(self, caminho: str | None) -> None:
        self._sac.definir_projeto(caminho)
        self._projeto.set_projeto(caminho)

    def ao_arquivo_salvo(self, caminho: str) -> None:
        raiz = self._sac._projeto_path
        if raiz is None:
            return
        try:
            Path(caminho).resolve().relative_to(raiz.resolve())
        except (OSError, ValueError):
            return
        self._sac.ao_arquivo_salvo(caminho)

    def gerar_para_commit(self) -> None:
        if self._sac._projeto_path is not None:
            self._sac.gerar_para_commit()

    def atualizar_tema(self, tema=None) -> None:
        atualizar = getattr(self._projeto, "atualizar_tema", None)
        if callable(atualizar):
            atualizar(tema)

    def closeEvent(self, event) -> None:
        self._sac.encerrar()
        super().closeEvent(event)

    def encerrar_threads_bg(self) -> None:
        self._sac.encerrar()
