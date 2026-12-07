# 📁 _PAINEL_DIREITO_/Ias/ias_perguntas.py
"""
Modelo de dados e widget de edição para as perguntas pré-definidas do PainelIA.

Formato novo  : list[dict]  — cada dict: {"categoria", "label", "prompt"}
Formato antigo: list[str]   — migrado automaticamente por migrar_perguntas()

Categorias definem botões separados no chat (um botão ▴ por categoria).
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox,
)

# Categorias sugeridas — o usuário pode digitar qualquer valor na coluna Categoria
CATEGORIAS_PADRAO = ["Análise", "Qualidade", "Extras"]


# ── Migração do formato antigo ─────────────────────────────────────────────────

def migrar_perguntas(perguntas: list) -> list:
    """
    Normaliza a lista de perguntas para o formato novo (list[dict]).
    Strings do formato antigo são migradas com categoria "Projeto".
    Dicts já no formato novo passam intactos.
    """
    resultado = []
    for p in perguntas:
        if isinstance(p, str):
            txt = p.strip()
            if txt:
                resultado.append({
                    "categoria": "Projeto",
                    "label":     txt[:40],
                    "prompt":    txt,
                })
        elif isinstance(p, dict):
            resultado.append(p)
    return resultado


# ── Widget reutilizável ────────────────────────────────────────────────────────

class PainelEditarPerguntas(QWidget):
    """
    Tabela editável de perguntas pré-definidas com suporte a categorias.
    Colunas: Categoria | Rótulo (botão) | Prompt (enviado à IA)

    Utilizado em:
      • painel_config_ia.py  — aba "Perguntas" do painel embutido no terminal
      • ias_dialogs.py       — aba "Perguntas" do popup ConfigDialog (fallback)
    """

    def __init__(self, perguntas: list, parent=None):
        super().__init__(parent)
        self._build()
        self.set_perguntas(perguntas)

    # ── Construção ─────────────────────────────────────────────────────────────

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(6)

        lbl = QLabel(
            "Cada categoria vira um botão separado no chat  ·  "
            "Rótulo = texto do menu  ·  Prompt = mensagem enviada à IA"
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color:#888; font-size:11px;")
        lay.addWidget(lbl)

        self._tbl = QTableWidget(0, 3)
        self._tbl.setHorizontalHeaderLabels(
            ["Categoria", "Rótulo (menu)", "Prompt (enviado à IA)"]
        )
        hh = self._tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        self._tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self._tbl.setAlternatingRowColors(True)
        self._tbl.verticalHeader().setVisible(False)
        self._tbl.setEditTriggers(
            QTableWidget.DoubleClicked | QTableWidget.EditKeyPressed
        )
        lay.addWidget(self._tbl, 1)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ Adicionar")
        btn_add.setToolTip("Adiciona uma linha nova à tabela")
        btn_add.clicked.connect(self._add_row)
        btn_rm = QPushButton("✕ Remover")
        btn_rm.setToolTip("Remove a linha selecionada")
        btn_rm.clicked.connect(self._rm_row)
        btn_up = QPushButton("↑")
        btn_up.setFixedWidth(30)
        btn_up.setToolTip("Move a linha selecionada para cima")
        btn_up.clicked.connect(self._move_up)
        btn_dn = QPushButton("↓")
        btn_dn.setFixedWidth(30)
        btn_dn.setToolTip("Move a linha selecionada para baixo")
        btn_dn.clicked.connect(self._move_down)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_rm)
        btn_row.addStretch()
        btn_row.addWidget(btn_up)
        btn_row.addWidget(btn_dn)
        lay.addLayout(btn_row)

    # ── API pública ────────────────────────────────────────────────────────────

    def set_perguntas(self, perguntas: list):
        """Popula a tabela a partir de uma lista (formato novo ou antigo)."""
        items = migrar_perguntas(perguntas)
        self._tbl.setRowCount(0)
        for item in items:
            self._inserir_linha(
                item.get("categoria") or "Projeto",
                item.get("label")     or "",
                item.get("prompt")    or "",
            )

    def get_perguntas(self) -> list:
        """Retorna a lista de perguntas no formato novo (list[dict])."""
        resultado = []
        for row in range(self._tbl.rowCount()):
            cat    = self._get_combo_text(row)
            item1  = self._tbl.item(row, 1)
            item2  = self._tbl.item(row, 2)
            label  = item1.text().strip() if item1 else ""
            prompt = item2.text().strip() if item2 else ""
            if not prompt and not label:
                continue
            resultado.append({
                "categoria": cat or "Projeto",
                "label":     label or prompt[:40],
                "prompt":    prompt or label,
            })
        return resultado

    # ── Ações de linha ─────────────────────────────────────────────────────────

    def _add_row(self):
        self._inserir_linha("Projeto", "", "")
        row = self._tbl.rowCount() - 1
        self._tbl.scrollToBottom()
        self._tbl.setCurrentCell(row, 1)
        self._tbl.editItem(self._tbl.item(row, 1))

    def _rm_row(self):
        row = self._tbl.currentRow()
        if row >= 0:
            self._tbl.removeRow(row)

    def _move_up(self):
        row = self._tbl.currentRow()
        if row > 0:
            self._trocar_linhas(row, row - 1)
            self._tbl.selectRow(row - 1)

    def _move_down(self):
        row = self._tbl.currentRow()
        if 0 <= row < self._tbl.rowCount() - 1:
            self._trocar_linhas(row, row + 1)
            self._tbl.selectRow(row + 1)

    # ── Helpers internos ───────────────────────────────────────────────────────

    def _inserir_linha(self, cat: str, label: str, prompt: str):
        row = self._tbl.rowCount()
        self._tbl.insertRow(row)
        combo = QComboBox()
        combo.addItems(CATEGORIAS_PADRAO)
        combo.setEditable(True)
        combo.setCurrentText(cat)
        self._tbl.setCellWidget(row, 0, combo)
        self._tbl.setItem(row, 1, QTableWidgetItem(label))
        self._tbl.setItem(row, 2, QTableWidgetItem(prompt))

    def _get_combo_text(self, row: int) -> str:
        combo = self._tbl.cellWidget(row, 0)
        return combo.currentText().strip() if isinstance(combo, QComboBox) else "Projeto"

    def _trocar_linhas(self, r1: int, r2: int):
        """Troca os dados (categoria, rótulo, prompt) entre as linhas r1 e r2."""
        cat1 = self._get_combo_text(r1)
        cat2 = self._get_combo_text(r2)
        for col in (1, 2):
            i1 = self._tbl.item(r1, col)
            i2 = self._tbl.item(r2, col)
            t1 = i1.text() if i1 else ""
            t2 = i2.text() if i2 else ""
            self._tbl.setItem(r1, col, QTableWidgetItem(t2))
            self._tbl.setItem(r2, col, QTableWidgetItem(t1))
        c1 = self._tbl.cellWidget(r1, 0)
        c2 = self._tbl.cellWidget(r2, 0)
        if isinstance(c1, QComboBox):
            c1.setCurrentText(cat2)
        if isinstance(c2, QComboBox):
            c2.setCurrentText(cat1)
