"""Painel de aviso usado quando o motor Git opcional não pode ser carregado."""
from types import SimpleNamespace

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class _ConexaoInativa:
    def connect(self, *args, **kwargs):
        return None


class PainelGitIndisponivel(QWidget):
    """Mantém a composição da janela principal sem simular funcionalidades Git."""

    def __init__(self, motivo: str, parent=None):
        super().__init__(parent)
        self.disponivel = False
        self.executavel = None
        self.commit_realizado = _ConexaoInativa()
        self.abrir_executavel_config = _ConexaoInativa()
        self._tela_projeto = SimpleNamespace(
            abrir_painel_git=_ConexaoInativa(),
            abrir_historico_terminal=_ConexaoInativa(),
        )

        layout = QVBoxLayout(self)
        mensagem = QLabel(f"Painel Git indisponível.\n{motivo}", self)
        mensagem.setWordWrap(True)
        layout.addWidget(mensagem)

    def conectar_painel_arquivos(self, painel):
        return None

    def set_arquivo_ativo(self, caminho: str):
        return None

    def set_projeto(self, caminho: str):
        return None

    def mostrar_executavel(self):
        return None
