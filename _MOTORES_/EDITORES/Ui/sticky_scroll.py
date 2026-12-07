# 📁 _MOTORES_.EDITORES/Ui/sticky_scroll.py
# -*- coding: utf-8 -*-
"""
StickyScroll — overlay de contexto (def/class atual) no topo do editor.

╔══════════════════════════════════════════════════════════════════════════╗
║  ⚠️  ZONA CRÍTICA — NÃO MEXA SEM LER ESTE AVISO                         ║
╠══════════════════════════════════════════════════════════════════════════╣
║                                                                          ║
║  _ultima_altura_margem (int, init=-1)                                    ║
║     Cache da última altura usada em setViewportMargins. ESSENCIAL para   ║
║     evitar a cascade de scroll:                                          ║
║       valueChanged → _ao_rolar → _atualizar → setViewportMargins         ║
║       → viewport resize → ensureCursorVisible → valueChanged → loop      ║
║     _pos_mostrar só chama atualizar_margem se a altura MUDOU.            ║
║     O path de hide() também só chama se não estava já em 0.             ║
║     Remover ou ignorar esse cache REINTRODUZ o bug de salto no scroll.  ║
║                                                                          ║
║  _ultima_linha_visivel (int, init=-1)                                    ║
║     Guard que impede _atualizar de rodar se firstVisibleBlock não mudou. ║
║     Sem ele, qualquer cursorPositionChanged (ex: digitação) recalcula    ║
║     o contexto inteiro desnecessariamente.                               ║
║                                                                          ║
╚══════════════════════════════════════════════════════════════════════════╝
"""
import re
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QColor
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_.recursos_editor import STICKY_ATIVO, STICKY_NOVO_ATIVO
_RE_CONTEXTO = re.compile(r"^\s*(async\s+def|def|class)\s+(\w+)")


def _separar_nome_resto(texto: str) -> tuple[str, str, str]:
    """Separa palavra-chave, nome e restante da assinatura sem alterar texto."""
    match = _RE_CONTEXTO.match(texto)
    if not match:
        return "", texto, ""
    return match.group(1), match.group(2), texto[match.end():]


class StickyScroll(QWidget):
    def __init__(self, editor):
        super().__init__(editor)          # filho do editor, não do viewport
        self._editor = editor
        self._labels: list[QLabel] = []
        self._sticky_ativo = STICKY_ATIVO
        self._sticky_novo_ativo = STICKY_NOVO_ATIVO

        t = tema_global().dados()
        fundo = t.get("editor", {}).get("fundo_calha", "#0d0d0d")
        self.setAttribute(Qt.WA_StyledBackground, True)
        r = int(fundo[1:3], 16)
        g = int(fundo[3:5], 16)
        b = int(fundo[5:7], 16)

        cor_borda = t.get("interface", {}).get("fundo_aba_ativa", "#2a2a3a")
        self.setStyleSheet(f"""
                    StickyScroll {{
                        background-color: rgba({r},{g},{b},220);
                        border-top: none;
                        border-left: none;
                        border-right: none;
                        border-bottom: 2px solid {cor_borda};
                    }}
                """)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 2, 8, 2)
        self._layout.setSpacing(0)
        self.hide()
        self._ultima_linha_visivel: int = -1
        self._ultima_altura_margem: int = -1  # cache: evita setViewportMargins redundante
        self._contexto_vazio_pendente = False
        self._atualizacao_pendente = False
        self._timer_atualizar = QTimer(self)
        self._timer_atualizar.setSingleShot(True)
        self._timer_atualizar.setInterval(16)
        self._timer_atualizar.timeout.connect(self._processar_atualizacao)
        editor.cursorPositionChanged.connect(self._atualizar)
        editor.updateRequest.connect(lambda rect, dy: self._reposicionar())
        editor.verticalScrollBar().valueChanged.connect(self._ao_rolar)

    def _reposicionar(self): # Largura: até o outline (não passa por cima dele).
        largura = self._editor.width()
        if hasattr(self._editor, '_outline') and self._editor._outline.isVisible():
            outline_x = self._editor._outline.x()
            if outline_x > 0:
                largura = outline_x
        self.setGeometry(0, 0, largura, self.height())
        self.raise_()

    # ⚠️  função grande (104 linhas)
    def _atualizar(self):
        if not self._sticky_ativo:
            return
        if self._sticky_novo_ativo:
            self._marcar_atualizacao_pendente()
            return
        self._atualizar_legado()

    def _marcar_atualizacao_pendente(self):
        if not self._editor.isVisible():
            return
        self._agendar_processamento()

    def _agendar_processamento(self):
        self._atualizacao_pendente = True
        if not self._timer_atualizar.isActive():
            self._timer_atualizar.start()

    def _atualizar_legado(self):
        editor = self._editor
        if not editor.isVisible():
            return

        if editor.document().blockCount() <= 1 and not editor.toPlainText().strip():
            return

        linha_atual = editor.firstVisibleBlock().blockNumber()
        if (
            linha_atual == self._ultima_linha_visivel
            and not self._contexto_vazio_pendente
        ):
            return  # posição de scroll não mudou — pula recálculo

        self._ultima_linha_visivel = linha_atual
        if not self._timer_atualizar.isActive():
            self._timer_atualizar.start()

    def _processar_atualizacao(self):
        if not self._sticky_ativo:
            return
        if self._sticky_novo_ativo:
            self._processar_atualizacao_novo()
            return
        self._processar_atualizacao_legado()

    def _processar_atualizacao_legado(self):
        editor = self._editor
        if not editor.isVisible():
            self._contexto_vazio_pendente = False
            return

        linha_atual = editor.firstVisibleBlock().blockNumber()
        self._ultima_linha_visivel = linha_atual

        contextos = []
        bloco = editor.document().findBlockByNumber(0)
        ultimo_indent = -1

        while bloco.isValid() and bloco.blockNumber() < linha_atual:
            texto = bloco.text()
            m = _RE_CONTEXTO.match(texto)
            if m:
                indent = len(texto) - len(texto.lstrip())
                entrada = (indent, texto.strip(), bloco.blockNumber())
                if indent > ultimo_indent:
                    contextos.append(entrada)
                    ultimo_indent = indent
                else:
                    contextos = [c for c in contextos if c[0] < indent]
                    contextos.append(entrada)
                    ultimo_indent = indent
            bloco = bloco.next()

        if not contextos:
            if not self._contexto_vazio_pendente:
                self._contexto_vazio_pendente = True
                self._timer_atualizar.start()
                return

            self._contexto_vazio_pendente = False
            self.hide()
            if self._ultima_altura_margem != 0:
                self._ultima_altura_margem = 0
                self._editor.metricas.atualizar_margem(topo=0)
            self._editor._atualizar_geometria_outline()

            return

        self._contexto_vazio_pendente = False
        self._pos_mostrar(contextos)

    def _processar_atualizacao_novo(self):
        editor = self._editor
        if not self._atualizacao_pendente:
            return
        self._atualizacao_pendente = False
        if not editor.isVisible():
            self._contexto_vazio_pendente = False
            return

        if editor.document().blockCount() <= 1 and not editor.toPlainText().strip():
            return

        # O sinal só agenda o timer; a linha e o contexto são lidos agora,
        # depois da rajada, para refletir a posição de rolagem mais recente.
        linha_atual = editor.firstVisibleBlock().blockNumber()
        if (
            linha_atual == self._ultima_linha_visivel
            and not self._contexto_vazio_pendente
        ):
            return
        self._ultima_linha_visivel = linha_atual

        contextos = []
        bloco = editor.document().findBlockByNumber(0)
        ultimo_indent = -1
        while bloco.isValid() and bloco.blockNumber() < linha_atual:
            texto = bloco.text()
            if _RE_CONTEXTO.match(texto):
                indent = len(texto) - len(texto.lstrip())
                entrada = (indent, texto.strip(), bloco.blockNumber())
                if indent > ultimo_indent:
                    contextos.append(entrada)
                    ultimo_indent = indent
                else:
                    contextos = [c for c in contextos if c[0] < indent]
                    contextos.append(entrada)
                    ultimo_indent = indent
            bloco = bloco.next()

        if not contextos:
            if not self._contexto_vazio_pendente:
                # Mantém o cabeçalho atual até o ciclo seguinte confirmar
                # que a posição mais recente realmente não tem contexto.
                self._contexto_vazio_pendente = True
                self._agendar_processamento()
                return

            self._contexto_vazio_pendente = False
            self.hide()
            if self._ultima_altura_margem != 0:
                self._ultima_altura_margem = 0
                editor.metricas.atualizar_margem(topo=0)
            # Ordem crítica: margem primeiro, geometria do Outline depois.
            editor._atualizar_geometria_outline()
            return

        self._contexto_vazio_pendente = False
        self._pos_mostrar_novo(contextos)

    def _pos_mostrar(self, contextos):
        editor = self._editor
        fonte = QFont(editor.font())
        fonte.setPointSize(max(8, editor.font().pointSize() + 1))

        sintaxe = tema_global().dados().get("editor", {}).get("sintaxe", {})
        cor_kw  = sintaxe.get("palavra_chave", "#c678dd")
        cor_fn  = sintaxe.get("funcao", "#61afef")
        cor_txt = sintaxe.get("variavel", "#e0e0e0")

        contextos_visiveis = contextos[:3]
        while len(self._labels) < len(contextos_visiveis):
            lbl = QLabel(self)
            lbl.setFont(fonte)
            lbl.setTextFormat(Qt.RichText)
            lbl.setStyleSheet(
                "background: transparent; padding: 1px 0; border: none;"
            )
            lbl.setCursor(Qt.PointingHandCursor)
            self._layout.addWidget(lbl)
            self._labels.append(lbl)

        for indice, (indent, texto, num) in enumerate(contextos_visiveis):
            kw, nome, resto = _separar_nome_resto(texto)
            pad  = '  ' * (indent // 4)

            lbl = self._labels[indice]
            lbl.setFont(fonte)
            cor_nome = cor_kw if kw.strip() == "class" else cor_fn
            lbl.setText(f'{pad}<span style="color:{cor_kw}">{kw} </span>'
                        f'<span style="color:{cor_nome}">{nome}</span>'
                        f'<span style="color:{cor_txt}">{resto}</span>')
            lbl.setToolTip(f"Ir para linha {num + 1}")
            def _clicar(e, n=num): # ir_para_linha agora usa scroll-to-top (não centerCursor), # portanto não precisamos mais esconder o StickyScroll antes # de navegar — o widget atualiza sozinho via cursorPositionChanged.
                self._editor.ir_para_linha(n + 1)
            lbl.mousePressEvent = _clicar
            lbl.show()

        for lbl in self._labels[len(contextos_visiveis):]:
            lbl.hide()

        self._reposicionar()
        self.setVisible(True)
        self.raise_()
        self.adjustSize()
        self._reposicionar()
        self.raise_()
        nova_h = self.height()
        # Só reaplica a margem se a altura estável realmente mudou.
        if nova_h != self._ultima_altura_margem:
            self._ultima_altura_margem = nova_h
            self._editor.metricas.atualizar_margem(topo=nova_h)
        # Ordem crítica: margem primeiro, geometria do Outline depois.
        self._editor._atualizar_geometria_outline()
        editor.viewport().update()

    def _pos_mostrar_novo(self, contextos):
        editor = self._editor
        fonte = QFont(editor.font())
        fonte.setPointSize(max(8, editor.font().pointSize() + 1))

        sintaxe = tema_global().dados().get("editor", {}).get("sintaxe", {})
        cor_kw = sintaxe.get("palavra_chave", "#c678dd")
        cor_fn = sintaxe.get("funcao", "#61afef")
        cor_txt = sintaxe.get("variavel", "#e0e0e0")
        contextos_visiveis = contextos[:3]

        # Preenche e dimensiona o layout enquanto o widget mantém sua
        # geometria anterior; Qt só poderá pintar o novo estado após a função.
        atualizacoes_anteriores = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            while len(self._labels) < len(contextos_visiveis):
                lbl = QLabel(self)
                lbl.setFont(fonte)
                lbl.setTextFormat(Qt.RichText)
                lbl.setStyleSheet(
                    "background: transparent; padding: 1px 0; border: none;"
                )
                lbl.setCursor(Qt.PointingHandCursor)
                self._layout.addWidget(lbl)
                self._labels.append(lbl)

            for indice, (indent, texto, num) in enumerate(contextos_visiveis):
                kw, nome, resto = _separar_nome_resto(texto)
                pad = "  " * (indent // 4)
                lbl = self._labels[indice]
                lbl.setFont(fonte)
                cor_nome = cor_kw if kw.strip() == "class" else cor_fn
                lbl.setText(
                    f'{pad}<span style="color:{cor_kw}">{kw} </span>'
                    f'<span style="color:{cor_nome}">{nome}</span>'
                    f'<span style="color:{cor_txt}">{resto}</span>'
                )
                lbl.setToolTip(f"Ir para linha {num + 1}")

                def _clicar(e, n=num):
                    self._editor.ir_para_linha(n + 1)

                lbl.mousePressEvent = _clicar
                lbl.show()

            for lbl in self._labels[len(contextos_visiveis):]:
                lbl.hide()

            self._layout.activate()
            altura_layout = self._layout.sizeHint().height()
            # Nunca publica altura de layout vazio/transitório (4 px).
            nova_h = max(5, altura_layout)
            self._reposicionar()
            self.resize(self.width(), nova_h)
            self._reposicionar()
        finally:
            self.setUpdatesEnabled(atualizacoes_anteriores)

        self.setVisible(True)
        self.raise_()

        # O cache continua representando a altura realmente aplicada à margem.
        if nova_h != self._ultima_altura_margem:
            self._ultima_altura_margem = nova_h
            editor.metricas.atualizar_margem(topo=nova_h)
        # Ordem crítica: margem primeiro, geometria do Outline depois.
        editor._atualizar_geometria_outline()
        editor.viewport().update()

    def _ao_rolar(self):
        if self._editor.isVisible():
            self._atualizar()
