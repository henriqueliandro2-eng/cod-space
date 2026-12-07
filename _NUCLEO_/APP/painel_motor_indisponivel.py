"""Placeholder visual comum para motores desativados ou indisponíveis."""

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class PainelMotorIndisponivel(QWidget):
    """Explica por que um espaço da carcaça não oferece aquela capacidade."""

    def __init__(self, motor: str, motivo: str, parent=None):
        super().__init__(parent)
        self.motor = motor
        self.motivo = motivo

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        texto = QLabel(f"{motor}\n\n{motivo}", self)
        texto.setWordWrap(True)
        texto.setStyleSheet("color: #9aa5a0; font-size: 12px;")
        layout.addWidget(texto)

    def atualizar_tema(self, tema: dict | None = None) -> None:
        """Mantém o contrato esperado pelos painéis de motor disponíveis.

        O placeholder usa uma apresentação neutra fixa, então não precisa
        reaplicar estilos quando a janela propaga uma atualização de tema.
        """
        return
