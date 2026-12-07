"""Visualização Git em uma única coluna para o editor principal da IDE."""

import os
import subprocess

from PySide6.QtCore import QObject, QRunnable, QRect, QSize, Qt, Signal, QThreadPool
from PySide6.QtGui import QColor, QPainter, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from COMPARTILHADO_.THREAD.diagnostico_workers import bind, event
from ._diff_alignment import alinhar_linhas_diff, alinhar_linhas_diff_unificado


_COR_GUTTER = "#171a20"
_COR_NUMERO = "#818895"
_COR_REMOVIDA = "#4a2429"
_COR_ADICIONADA = "#21402e"
_COR_TXT_REMOVIDA = "#f08a91"
_COR_TXT_ADICIONADA = "#68d69b"
_COR_BORDA = "#343944"


class _SinaisCargaDiff(QObject):
    concluido = Signal(int, object)


class _CarregarDiff(QRunnable):
    """Busca HEAD e alinha o conteúdo fora da thread visual."""

    def __init__(self, request_id: int, projeto: str, arquivo: str,
                 texto_atual: str, encoding: str, task: str,
                 editor, edit_generation: int):
        super().__init__()
        self.setAutoDelete(True)
        self.request_id = request_id
        self.projeto = projeto
        self.arquivo = arquivo
        self.texto_atual = texto_atual
        self.encoding = encoding or "utf-8"
        self.sinais = _SinaisCargaDiff()
        self.task = task
        self.editor = editor
        self.edit_generation = edit_generation
        bind(self.sinais, "DIFF", task, editor, edit_generation)

    def run(self):
        event("RUN_ENTER", "DIFF", self.task, obj=self.sinais, editor=self.editor)
        try:
            texto_anterior, mensagem = self._ler_head()
            resultado = alinhar_linhas_diff_unificado(
                texto_anterior, self.texto_atual
            )
            resultado["lado_a_lado"] = alinhar_linhas_diff(
                texto_anterior, self.texto_atual
            )
            resultado["mensagem"] = mensagem
        except Exception as exc:
            resultado = alinhar_linhas_diff_unificado("", self.texto_atual)
            resultado["lado_a_lado"] = alinhar_linhas_diff("", self.texto_atual)
            resultado["mensagem"] = f"Não foi possível ler o Git: {exc}"
            resultado["erro"] = True
            resultado["adicionadas"] = 0
            resultado["removidas"] = 0
            event("ERROR", "DIFF", self.task, obj=self.sinais,
                  editor=self.editor, error=str(exc))
        try:
            self.sinais.concluido.emit(self.request_id, resultado)
            event("RESULT_EMITTED", "DIFF", self.task, obj=self.sinais,
                  editor=self.editor, changes_count=resultado["adicionadas"] + resultado["removidas"])
        finally:
            event("RUN_EXIT", "DIFF", self.task, obj=self.sinais, editor=self.editor)
            event("FINISHED", "DIFF", self.task, obj=self.sinais, editor=self.editor)

    def _executar_git(self, args, cwd):
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            timeout=12,
            **opcoes_processo_sem_console(capturar_saida=True),
        )

    def _ler_head(self) -> tuple[str, str]:
        projeto = os.path.abspath(self.projeto or os.path.dirname(self.arquivo))
        arquivo = os.path.abspath(self.arquivo)
        topo = self._executar_git(["rev-parse", "--show-toplevel"], projeto)
        if topo.returncode != 0:
            raise RuntimeError("Não foi possível localizar o repositório Git.")

        raiz_git = os.path.abspath(topo.stdout.decode("utf-8", errors="replace").strip())
        try:
            if os.path.commonpath((raiz_git, arquivo)) != raiz_git:
                raise RuntimeError("O arquivo aberto está fora do repositório Git.")
        except ValueError:
            raise RuntimeError("O arquivo aberto está fora do repositório Git.")

        relativo = os.path.relpath(arquivo, raiz_git).replace(os.sep, "/")
        head = self._executar_git(["rev-parse", "--verify", "HEAD"], raiz_git)
        if head.returncode != 0:
            raise RuntimeError("O repositório ainda não tem um commit para comparar.")

        conteudo = self._executar_git(["show", f"HEAD:{relativo}"], raiz_git)
        if conteudo.returncode != 0:
            return "", "O arquivo ainda não existe no último commit; tratado como novo."

        try:
            anterior = conteudo.stdout.decode(self.encoding, errors="replace")
        except LookupError:
            anterior = conteudo.stdout.decode("utf-8", errors="replace")
        return anterior, ""


class _AreaNumerosDiff(QWidget):
    def __init__(self, editor):
        super().__init__(editor)

    def sizeHint(self):
        return QSize(self.editor.largura_area_numeros(), 0)

    @property
    def editor(self):
        return self.parent()

    def paintEvent(self, event):
        self.editor.pintar_numeros(event)


class _PainelCodigoDiff(QPlainTextEdit):
    """Uma coluna somente leitura, com números e marcadores no gutter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._numeros_antes: list[int | None] = []
        self._numeros_depois: list[int | None] = []
        self._tipos_linha: list[str] = []
        self._gutter_duplo = True
        self._area_numeros = _AreaNumerosDiff(self)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFrameStyle(QFrame.NoFrame)
        self.setStyleSheet(
            "QPlainTextEdit { background:#1b1d24; color:#d6d9df; "
            "selection-background-color:#3e526e; padding:4px; }"
        )
        self.blockCountChanged.connect(self._atualizar_largura_gutter)
        self.updateRequest.connect(self._atualizar_gutter)
        self._atualizar_largura_gutter(0)

    def largura_area_numeros(self) -> int:
        largura_coluna = self._largura_coluna_numero()
        return (
            largura_coluna * 2 + 18
            if self._gutter_duplo
            else largura_coluna + 12
        )

    def _largura_coluna_numero(self) -> int:
        maior = max(
            (
                numero or 0
                for numero in self._numeros_antes + self._numeros_depois
            ),
            default=0,
        )
        digitos = max(2, len(str(max(1, maior))))
        return self.fontMetrics().horizontalAdvance("9") * digitos + 4

    def _atualizar_largura_gutter(self, _):
        self.setViewportMargins(self.largura_area_numeros(), 0, 0, 0)

    def _atualizar_gutter(self, rect: QRect, dy: int):
        if dy:
            self._area_numeros.scroll(0, dy)
        else:
            self._area_numeros.update(
                0, rect.y(), self._area_numeros.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._atualizar_largura_gutter(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.contentsRect()
        self._area_numeros.setGeometry(
            QRect(rect.left(), rect.top(), self.largura_area_numeros(), rect.height())
        )

    def definir_linhas(
        self, linhas, numeros_antes, numeros_depois, tipos, gutter_duplo=True
    ):
        self._numeros_antes = list(numeros_antes)
        self._numeros_depois = list(numeros_depois)
        self._tipos_linha = list(tipos)
        self._gutter_duplo = gutter_duplo
        self.setPlainText("\n".join(linhas))
        self._atualizar_largura_gutter(0)

        selecoes = []
        cores = {
            "removida": (QColor(_COR_REMOVIDA), QColor(_COR_TXT_REMOVIDA)),
            "adicionada": (QColor(_COR_ADICIONADA), QColor(_COR_TXT_ADICIONADA)),
        }
        for indice, tipo in enumerate(self._tipos_linha):
            cores_linha = cores.get(tipo)
            if cores_linha is None:
                continue
            bloco = self.document().findBlockByNumber(indice)
            if not bloco.isValid():
                continue
            formato = QTextCharFormat()
            formato.setBackground(cores_linha[0])
            formato.setForeground(cores_linha[1])
            formato.setProperty(QTextFormat.FullWidthSelection, True)
            selecao = QTextEdit.ExtraSelection()
            selecao.cursor = QTextCursor(bloco)
            selecao.format = formato
            selecoes.append(selecao)
        self.setExtraSelections(selecoes)
        self._area_numeros.update()

    def pintar_numeros(self, event):
        painter = QPainter(self._area_numeros)
        painter.fillRect(event.rect(), QColor(_COR_GUTTER))
        largura_numero = self._largura_coluna_numero()
        x_separador = largura_numero + 9
        if self._gutter_duplo:
            painter.setPen(QColor(_COR_BORDA))
            painter.drawLine(
                x_separador,
                event.rect().top(),
                x_separador,
                event.rect().bottom(),
            )

        bloco = self.firstVisibleBlock()
        numero_bloco = bloco.blockNumber()
        topo = int(self.blockBoundingGeometry(bloco).translated(
            self.contentOffset()
        ).top())
        altura_linha = self.fontMetrics().height()

        while bloco.isValid() and topo <= event.rect().bottom():
            fundo = topo + int(self.blockBoundingRect(bloco).height())
            if bloco.isVisible() and fundo >= event.rect().top():
                numero_antes = (
                    self._numeros_antes[numero_bloco]
                    if numero_bloco < len(self._numeros_antes)
                    else None
                )
                numero_depois = (
                    self._numeros_depois[numero_bloco]
                    if numero_bloco < len(self._numeros_depois)
                    else None
                )
                tipo = (
                    self._tipos_linha[numero_bloco]
                    if numero_bloco < len(self._tipos_linha)
                    else "igual"
                )
                cor_antes = (
                    QColor(_COR_TXT_REMOVIDA)
                    if tipo == "removida"
                    else QColor(_COR_NUMERO)
                )
                cor_depois = (
                    QColor(_COR_TXT_ADICIONADA)
                    if tipo == "adicionada"
                    else QColor(_COR_NUMERO)
                )
                if self._gutter_duplo and numero_antes is not None:
                    painter.setPen(cor_antes)
                    painter.drawText(
                        0,
                        topo,
                        largura_numero + 4,
                        altura_linha,
                        Qt.AlignRight | Qt.AlignVCenter,
                        str(numero_antes),
                    )
                if not self._gutter_duplo:
                    numero_unico = (
                        numero_antes if numero_antes is not None else numero_depois
                    )
                    cor_unica = (
                        cor_antes if numero_antes is not None else cor_depois
                    )
                    if numero_unico is not None:
                        painter.setPen(cor_unica)
                        painter.drawText(
                            0,
                            topo,
                            self._area_numeros.width() - 6,
                            altura_linha,
                            Qt.AlignRight | Qt.AlignVCenter,
                            str(numero_unico),
                        )
                elif numero_depois is not None:
                    painter.setPen(cor_depois)
                    painter.drawText(
                        x_separador + 5,
                        topo,
                        largura_numero + 4,
                        altura_linha,
                        Qt.AlignRight | Qt.AlignVCenter,
                        str(numero_depois),
                    )
            bloco = bloco.next()
            numero_bloco += 1
            topo = fundo
        painter.end()


class _VisualizadorDiffUnificado(QFrame):
    fechar_solicitado = Signal()

    def __init__(self, editor):
        super().__init__(editor)
        self._editor = editor
        self._request_id = 0
        self._sinais_carga = None
        self._modo_lado_a_lado = False
        self.setObjectName("VisualizadorDiffUnificado")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QFrame#VisualizadorDiffUnificado {{ background:#1b1d24; "
            f"border:1px solid {_COR_BORDA}; }}"
        )
        self._construir()
        self.hide()

    def _construir(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        topo = QWidget(self)
        topo.setStyleSheet(f"background:#262a33; border-bottom:1px solid {_COR_BORDA};")
        linha_topo = QHBoxLayout(topo)
        linha_topo.setContentsMargins(12, 5, 8, 5)
        self._titulo = QLabel("Comparação com Git")
        self._estado = QLabel("Abrindo comparação…")
        self._titulo.setStyleSheet("color:#d6d9df;")
        self._estado.setStyleSheet("color:#9da5b2;")
        botao_fechar = QPushButton("✕")
        botao_fechar.setFixedSize(26, 24)
        botao_fechar.setCursor(Qt.PointingHandCursor)
        botao_fechar.setToolTip("Fechar comparação")
        botao_fechar.setStyleSheet(
            "color:#c8cdd5; background:transparent; border:none;"
        )
        botao_fechar.clicked.connect(self.fechar_solicitado)
        linha_topo.addWidget(self._titulo)
        linha_topo.addSpacing(14)
        linha_topo.addWidget(self._estado, 1)
        linha_topo.addWidget(botao_fechar)
        layout.addWidget(topo)

        legenda = QWidget(self)
        legenda.setStyleSheet("background:#20232a;")
        self._legenda = legenda
        linha_legenda = QHBoxLayout(legenda)
        linha_legenda.setContentsMargins(12, 5, 10, 5)
        linha_legenda.setSpacing(16)
        versao_anterior = QLabel("HEAD · numeração original")
        versao_anterior.setStyleSheet(f"color:{_COR_TXT_REMOVIDA};")
        versao_atual = QLabel("ATUAL · numeração atual")
        versao_atual.setStyleSheet(f"color:{_COR_TXT_ADICIONADA};")
        linha_legenda.addWidget(versao_anterior)
        linha_legenda.addWidget(versao_atual)
        linha_legenda.addStretch(1)
        layout.addWidget(legenda)

        self._visualizacoes = QStackedWidget(self)
        self._codigo = _PainelCodigoDiff(self._visualizacoes)
        self._codigo.setFont(self._editor.font())
        self._visualizacoes.addWidget(self._codigo)

        lado_a_lado = QWidget(self._visualizacoes)
        layout_lado_a_lado = QVBoxLayout(lado_a_lado)
        layout_lado_a_lado.setContentsMargins(0, 0, 0, 0)
        layout_lado_a_lado.setSpacing(0)
        self._pagina_lado_a_lado = lado_a_lado
        cabecalhos = QWidget(lado_a_lado)
        cabecalhos.setStyleSheet("background:#20232a;")
        linha_cabecalhos = QHBoxLayout(cabecalhos)
        linha_cabecalhos.setContentsMargins(10, 5, 10, 5)
        antes = QLabel("ANTES · último commit (HEAD)")
        depois = QLabel("DEPOIS · conteúdo atual")
        antes.setStyleSheet(f"color:{_COR_TXT_REMOVIDA}; font-weight:bold;")
        depois.setStyleSheet(f"color:{_COR_TXT_ADICIONADA}; font-weight:bold;")
        linha_cabecalhos.addWidget(antes, 1)
        linha_cabecalhos.addWidget(depois, 1)
        layout_lado_a_lado.addWidget(cabecalhos)

        self._antes = _PainelCodigoDiff(lado_a_lado)
        self._depois = _PainelCodigoDiff(lado_a_lado)
        self._antes.setFont(self._editor.font())
        self._depois.setFont(self._editor.font())
        self._splitter = QSplitter(Qt.Horizontal, lado_a_lado)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setStyleSheet(
            f"QSplitter::handle {{ background:{_COR_BORDA}; width:2px; }}"
        )
        self._splitter.addWidget(self._antes)
        self._splitter.addWidget(self._depois)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 1)
        layout_lado_a_lado.addWidget(self._splitter, 1)
        self._antes.verticalScrollBar().valueChanged.connect(
            self._depois.verticalScrollBar().setValue
        )
        self._depois.verticalScrollBar().valueChanged.connect(
            self._antes.verticalScrollBar().setValue
        )
        self._antes.horizontalScrollBar().valueChanged.connect(
            self._depois.horizontalScrollBar().setValue
        )
        self._depois.horizontalScrollBar().valueChanged.connect(
            self._antes.horizontalScrollBar().setValue
        )
        self._visualizacoes.addWidget(lado_a_lado)
        layout.addWidget(self._visualizacoes, 1)

    def carregar(self, arquivo: str, projeto: str, texto_atual: str, encoding: str):
        self._desconectar_carga()
        self._request_id += 1
        request_id = self._request_id
        self._titulo.setText(f"Comparando · {os.path.basename(arquivo) or arquivo}")
        self._estado.setText("Lendo a versão do último commit…")
        self._codigo.definir_linhas(
            ["Carregando…"], [None], [None], ["igual"]
        )
        for painel in (self._antes, self._depois):
            painel.definir_linhas(
                ["Carregando…"], [None], [None], ["igual"], gutter_duplo=False
            )
        from COMPARTILHADO_.THREAD.diagnostico_workers import edit_generation, new_task

        geracao = edit_generation(self._editor)
        task = new_task("DIFF", self._editor, geracao)
        worker = _CarregarDiff(
            request_id, projeto, arquivo, texto_atual, encoding,
            task, self._editor, geracao,
        )
        self._sinais_carga = worker.sinais
        self._sinais_carga.concluido.connect(self._ao_carregar)
        event("START_REQUESTED", "DIFF", task, obj=worker.sinais,
              editor=self._editor, edit_generation=geracao)
        QThreadPool.globalInstance().start(worker)

    def _ao_carregar(self, request_id: int, resultado: dict):
        if request_id != self._request_id or not self.isVisible():
            return
        self._desconectar_carga()
        self._codigo.definir_linhas(
            resultado["linhas"],
            resultado["numeros_antes"],
            resultado["numeros_depois"],
            resultado["tipos"],
        )
        self._codigo.verticalScrollBar().setValue(0)
        alinhado = resultado["lado_a_lado"]
        alteradas_antes = set(alinhado["alteradas_antes"])
        alteradas_depois = set(alinhado["alteradas_depois"])
        tipos_antes = [
            "removida" if indice in alteradas_antes else "igual"
            for indice in range(len(alinhado["linhas_antes"]))
        ]
        tipos_depois = [
            "adicionada" if indice in alteradas_depois else "igual"
            for indice in range(len(alinhado["linhas_depois"]))
        ]
        self._antes.definir_linhas(
            alinhado["linhas_antes"],
            alinhado["numeros_antes"],
            [None] * len(alinhado["linhas_antes"]),
            tipos_antes,
            gutter_duplo=False,
        )
        self._depois.definir_linhas(
            alinhado["linhas_depois"],
            [None] * len(alinhado["linhas_depois"]),
            alinhado["numeros_depois"],
            tipos_depois,
            gutter_duplo=False,
        )
        self._antes.verticalScrollBar().setValue(0)
        self._depois.verticalScrollBar().setValue(0)

        mensagem = resultado.get("mensagem", "")
        removidas = resultado["removidas"]
        adicionadas = resultado["adicionadas"]
        if resultado.get("erro"):
            self._estado.setText(mensagem)
        elif removidas or adicionadas:
            resumo = f"{adicionadas} adições · {removidas} remoções"
            self._estado.setText(f"{mensagem}  {resumo}".strip())
        elif mensagem:
            self._estado.setText(mensagem)
        else:
            self._estado.setText("Nenhuma diferença entre HEAD e o conteúdo atual.")

    def alternar_layout(self) -> bool:
        """Alterna entre a coluna unificada e os painéis lado a lado."""
        self._modo_lado_a_lado = not self._modo_lado_a_lado
        self._legenda.setVisible(not self._modo_lado_a_lado)
        self._visualizacoes.setCurrentWidget(
            self._pagina_lado_a_lado if self._modo_lado_a_lado else self._codigo
        )
        return self._modo_lado_a_lado

    def posicionar(self):
        altura_status = getattr(getattr(self._editor, "_barra_status", None), "ALTURA", 22)
        self.setGeometry(
            0,
            0,
            max(0, self._editor.width()),
            max(0, self._editor.height() - altura_status),
        )

    def ocultar(self):
        self._request_id += 1
        self._desconectar_carga()
        self._modo_lado_a_lado = False
        self._legenda.show()
        self._visualizacoes.setCurrentWidget(self._codigo)
        self.hide()

    def _desconectar_carga(self):
        sinais = self._sinais_carga
        if sinais is None:
            return
        try:
            sinais.concluido.disconnect(self._ao_carregar)
        except (RuntimeError, TypeError):
            pass
        self._sinais_carga = None
