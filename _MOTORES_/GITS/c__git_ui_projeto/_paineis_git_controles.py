"""Controles compactos da aba Git: Ignore Global e envios pendentes."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..git_callback_safety import formatar_tamanho as _formatar_tamanho
from ..git_ui_utils import _botao
from CONFIGURA_ import LIMITE_ARQUIVO_GIT_GRANDE_BYTES
from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.UTILITARIOS.tema_widgets import aplicar_tema_widget_tree


class PainelIgnoreGlobal(QWidget):
    def __init__(self, gerenciador, git_cmd: str, ao_limpar, parent=None):
        super().__init__(parent)
        self._gerenciador = gerenciador
        self._git_cmd = git_cmd
        self._ao_limpar = ao_limpar

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(10, 10, 10, 10)
        raiz.setSpacing(8)

        titulo = QLabel("Ignore Global da hen IDE")
        titulo.setStyleSheet("font-size:12px; font-weight:bold; color:#4ec994;")
        raiz.addWidget(titulo)

        descricao = QLabel(
            "Padrões separados por vírgula. Eles ficam na pasta de dados do "
            "usuário e se aplicam a todos os projetos Git da IDE."
        )
        descricao.setWordWrap(True)
        descricao.setStyleSheet("font-size:10px; color:#777;")
        raiz.addWidget(descricao)

        self._entrada = QLineEdit(gerenciador.texto())
        self._entrada.setPlaceholderText(".env, .venv/, dist/, *.pyc")
        self._entrada.setStyleSheet(
            "QLineEdit { background:#0a0a0a; color:#c9d1d9;"
            " border:1px solid #2a2a2a; border-radius:3px;"
            " padding:6px; font-size:10px; }"
            "QLineEdit:focus { border-color:#4ec994; }"
        )
        self._entrada.textChanged.connect(self._agendar_salvamento)
        self._entrada.editingFinished.connect(self._salvar_regras)
        raiz.addWidget(self._entrada)

        botoes = QHBoxLayout()
        self._btn_salvar = _botao("Salvar regras")
        self._btn_salvar.clicked.connect(self._salvar_regras)
        botoes.addWidget(self._btn_salvar)

        self._btn_limpar = _botao("Limpar bloqueados do cache Git agora")
        self._btn_limpar.clicked.connect(self._ao_limpar)
        botoes.addWidget(self._btn_limpar)
        botoes.addStretch(1)
        raiz.addLayout(botoes)

        self._estado = QLabel("")
        self._estado.setWordWrap(True)
        self._estado.setStyleSheet("font-size:9px; color:#777;")
        raiz.addWidget(self._estado)
        raiz.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(450)
        self._timer.timeout.connect(self._salvar_regras)
        self._salvar_regras()

    def _agendar_salvamento(self, _texto: str):
        self._timer.start()

    def _salvar_regras(self):
        self._timer.stop()
        try:
            self._gerenciador.salvar(self._entrada.text())
            _arquivo, aviso = self._gerenciador.arquivo_para_git(self._git_cmd)
        except (OSError, RuntimeError) as exc:
            self._estado.setText(f"Não consegui salvar as regras: {exc}")
            self._estado.setStyleSheet("font-size:9px; color:#e06c75;")
            return
        if aviso:
            self._estado.setText(
                f"Regras salvas; o Git global não foi alterado: {aviso}"
            )
            self._estado.setStyleSheet("font-size:9px; color:#e5c07b;")
        else:
            self._estado.setText(
                "Regras salvas e aplicadas pelo Git para os próximos comandos."
            )
            self._estado.setStyleSheet("font-size:9px; color:#4ec994;")

    def mostrar_resultado_limpeza(self, mensagem: str, erro: bool = False):
        self._estado.setText(mensagem)
        cor = "#e06c75" if erro else "#4ec994"
        self._estado.setStyleSheet(f"font-size:9px; color:{cor};")

    def recarregar_regras(self):
        """Atualiza o campo depois de uma ação feita na aba Bloqueados."""
        texto = self._gerenciador.texto()
        bloqueado = self._entrada.blockSignals(True)
        self._entrada.setText(texto)
        self._entrada.blockSignals(bloqueado)
        self._salvar_regras()


class PainelCommitsPendentes(QWidget):
    def __init__(
        self,
        ao_enviar_ate,
        ao_desfazer_ultimo,
        ao_limpar_historico=None,
        parent=None,
    ):
        super().__init__(parent)
        self._ao_enviar_ate = ao_enviar_ate
        self._ao_desfazer_ultimo = ao_desfazer_ultimo
        self._ao_limpar_historico = ao_limpar_historico

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 4, 0, 0)
        raiz.setSpacing(4)

        self._estado = QLabel("Carregue as versões pendentes para enviar.")
        self._estado.setWordWrap(True)
        self._estado.setStyleSheet("font-size:10px; color:#777; padding:2px;")
        raiz.addWidget(self._estado)

        self._alerta_bloqueio = QFrame()
        self._alerta_bloqueio.setStyleSheet(
            "QFrame { background:#25170d; border:1px solid #704a20;"
            " border-radius:4px; }"
        )
        lay_alerta = QVBoxLayout(self._alerta_bloqueio)
        lay_alerta.setContentsMargins(8, 7, 8, 7)
        lay_alerta.setSpacing(5)
        self._texto_bloqueio = QLabel("")
        self._texto_bloqueio.setWordWrap(True)
        self._texto_bloqueio.setTextFormat(Qt.PlainText)
        self._texto_bloqueio.setStyleSheet(
            "font-size:10px; font-weight:bold; color:#f0c27b;"
            " background:transparent; border:none;"
        )
        lay_alerta.addWidget(self._texto_bloqueio)
        self._btn_limpar_historico = _botao(
            "Limpar histórico preso e destravar envio"
        )
        self._btn_limpar_historico.setToolTip(
            "Reescreve somente o histórico Git local para retirar os caminhos "
            "bloqueados. Os arquivos do projeto continuam no disco."
        )
        if self._ao_limpar_historico:
            self._btn_limpar_historico.clicked.connect(
                self._ao_limpar_historico
            )
        lay_alerta.addWidget(self._btn_limpar_historico)
        self._alerta_bloqueio.hide()
        raiz.addWidget(self._alerta_bloqueio)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:#0d0d0d; }")
        self._conteudo = QWidget()
        self._linhas = QVBoxLayout(self._conteudo)
        self._linhas.setContentsMargins(2, 2, 2, 2)
        self._linhas.setSpacing(4)
        self._linhas.addStretch(1)
        self._scroll.setWidget(self._conteudo)
        raiz.addWidget(self._scroll, 1)

        self._btn_desfazer = QPushButton(
            "Desfazer último commit local (git reset --soft HEAD~1)"
        )
        self._btn_desfazer.setToolTip(
            "Remove o commit mais recente de HEAD, mantendo os arquivos "
            "no disco e as alterações preparadas para um novo commit."
        )
        self._btn_desfazer.setStyleSheet(
            "QPushButton { background:#3a0a0a; color:#e6a0a0;"
            " border:1px solid #5a1a1a; border-radius:3px;"
            " padding:5px 7px; font-size:9px; text-align:left; }"
            "QPushButton:hover { background:#551010; }"
        )
        self._btn_desfazer.clicked.connect(self._ao_desfazer_ultimo)
        self._btn_desfazer.hide()
        raiz.addWidget(self._btn_desfazer)
        self.atualizar_tema()

    def atualizar_tema(self, tema=None):
        """Aplica a paleta ativa aos avisos, cards e controles de envio."""
        aplicar_tema_widget_tree(self, tema or tema_global())

    def definir_carregando(self, mensagem: str = "Consultando commits pendentes..."):
        self._limpar_linhas()
        self._estado.setText(mensagem)
        self._estado.setStyleSheet("font-size:10px; color:#777; padding:2px;")
        self._btn_desfazer.hide()

    def definir_erro(self, mensagem: str):
        self._limpar_linhas()
        self._estado.setText(mensagem)
        self._estado.setStyleSheet("font-size:10px; color:#e06c75; padding:2px;")
        self._btn_desfazer.hide()

    def definir_commits(
        self,
        commits: list[dict],
        possui_arquivo_pesado: bool,
        tamanho_total_bytes: int | None = None,
        arquivos_bloqueados: list[dict] | None = None,
    ):
        self._limpar_linhas()
        bloqueados = arquivos_bloqueados or []
        if bloqueados:
            grandes = [
                item for item in bloqueados
                if not item.get("eh_pasta")
                and int(item.get("tamanho_bytes", 0) or 0)
                >= LIMITE_ARQUIVO_GIT_GRANDE_BYTES
            ]
            ignorados = [
                item for item in bloqueados
                if any(
                    motivo in {".gitignore", "Ignore Global"}
                    for motivo in item.get("motivos", [])
                )
            ]
            secoes = []
            if grandes:
                detalhes_grandes = "\n".join(
                    f"• {item.get('caminho', '')} — "
                    f"{int(item.get('tamanho_bytes', 0) or 0):,} bytes"
                    for item in grandes[:8]
                )
                secoes.append(
                    "Envio bloqueado: arquivo(s) individual(is) com pelo "
                    "menos 100 MiB:\n" + detalhes_grandes
                )
            if ignorados and not grandes:
                detalhes_ignorados = "\n".join(
                    f"• {item.get('caminho', '')}"
                    for item in ignorados[:8]
                )
                secoes.append(
                    "Aviso: os commits pendentes contêm arquivos listados "
                    "no .gitignore / Ignore Global\n" + detalhes_ignorados
                )
            elif ignorados:
                detalhes_ignorados = "\n".join(
                    f"• {item.get('caminho', '')}"
                    for item in ignorados[:8]
                )
                secoes.append(
                    "Arquivos listados no .gitignore / Ignore Global:\n"
                    + detalhes_ignorados
                )
            if not secoes:
                detalhes = "\n".join(
                    f"• {item.get('caminho', '')} — "
                    f"{', '.join(item.get('motivos', []))}"
                    for item in bloqueados[:8]
                )
                secoes.append(
                    "Aviso: há pastas com tamanho total acima do limite; "
                    "isso não bloqueia o envio:\n"
                    + detalhes
                )
            self._texto_bloqueio.setText("\n\n".join(secoes))
            if grandes:
                self._texto_bloqueio.setStyleSheet(
                    "font-size:10px; font-weight:bold; color:#e06c75;"
                    " background:transparent; border:none;"
                )
            else:
                self._texto_bloqueio.setStyleSheet(
                    "font-size:10px; font-weight:bold; color:#f0c27b;"
                    " background:transparent; border:none;"
                )
            self._alerta_bloqueio.show()
        else:
            self._alerta_bloqueio.hide()

        if not commits:
            self._estado.setText("Nenhuma versão local pendente para enviar · 0 B.")
            self._estado.setStyleSheet("font-size:10px; color:#777; padding:2px;")
            self._btn_desfazer.hide()
            return

        if tamanho_total_bytes is None:
            tamanho_total_bytes = sum(
                int(commit.get("tamanho_bytes", 0) or 0)
                for commit in commits
            )
        self._estado.setText(
            f"{len(commits)} versão(ões) pendente(s) · "
            f"{_formatar_tamanho(tamanho_total_bytes)} estimados."
        )
        self._estado.setStyleSheet("font-size:10px; color:#c9d1d9; padding:2px;")

        for commit in commits:
            self._linhas.insertWidget(
                self._linhas.count() - 1,
                self._criar_linha(commit),
            )
        self._btn_desfazer.setVisible(possui_arquivo_pesado)

    def _limpar_linhas(self):
        while self._linhas.count() > 1:
            item = self._linhas.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _criar_linha(self, commit: dict) -> QWidget:
        linha = QWidget()
        linha.setStyleSheet(
            "QWidget { background:#111418; border:1px solid #252a30;"
            " border-radius:4px; }"
        )
        layout = QVBoxLayout(linha)
        layout.setContentsMargins(7, 6, 7, 6)
        layout.setSpacing(3)

        topo = QHBoxLayout()
        versao = commit.get("versao") or "Sem badge de versão"
        lbl_versao = QLabel(versao)
        lbl_versao.setStyleSheet(
            "font-size:9px; font-weight:bold; color:#4ec994;"
            " background:#13251d; border-radius:3px; padding:2px 5px;"
        )
        topo.addWidget(lbl_versao)
        topo.addStretch(1)
        tamanho = _formatar_tamanho(commit.get("tamanho_bytes", 0))
        lbl_tamanho = QLabel(tamanho)
        lbl_tamanho.setStyleSheet("font-size:9px; color:#999;")
        topo.addWidget(lbl_tamanho)
        layout.addLayout(topo)

        mensagem = QLabel(commit.get("mensagem") or "—")
        mensagem.setWordWrap(True)
        mensagem.setStyleSheet("font-size:10px; color:#c9d1d9;")
        layout.addWidget(mensagem)

        meta = QLabel(
            f"{commit.get('hash_curto', '')}  ·  {commit.get('quando', '')}"
        )
        meta.setStyleSheet("font-size:9px; color:#626a73;")
        layout.addWidget(meta)

        arquivos = commit.get("arquivos_pesados", [])
        if arquivos:
            aviso = QLabel("Arquivo(s) no limite GitHub: " + ", ".join(
                f"{item['caminho']} ({int(item.get('tamanho_bytes', 0)):,} bytes)"
                for item in arquivos[:3]
            ))
            aviso.setWordWrap(True)
            aviso.setStyleSheet("font-size:9px; color:#e06c75;")
            layout.addWidget(aviso)

        ignorados = list(commit.get("arquivos_ignorados", []))
        ignorados.extend(
            item.get("caminho", "")
            for item in commit.get("arquivos_bloqueados", [])
            if any(
                motivo in {".gitignore", "Ignore Global"}
                for motivo in item.get("motivos", [])
            )
        )
        ignorados = list(dict.fromkeys(caminho for caminho in ignorados if caminho))
        if ignorados:
            aviso = QLabel(
                "Aviso: listado no .gitignore / Ignore Global: "
                + ", ".join(ignorados[:3])
            )
            aviso.setWordWrap(True)
            aviso.setStyleSheet("font-size:9px; color:#e5c07b;")
            layout.addWidget(aviso)

        enviar = _botao("Enviar até esta versão")
        enviar.setFixedHeight(24)
        enviar.clicked.connect(
            lambda _checked=False, c=commit: self._ao_enviar_ate(c)
        )
        layout.addWidget(enviar)
        aplicar_tema_widget_tree(linha, tema_global())
        return linha


class PainelBloqueados(QWidget):
    """Lista itens bloqueados no índice atual ou nos commits locais pendentes."""

    def __init__(
        self,
        ao_remover_indice,
        ao_purgar_commit,
        ao_adicionar_ignore_global,
        ao_remover_ignore_global,
        parent=None,
    ):
        super().__init__(parent)
        self._ao_remover_indice = ao_remover_indice
        self._ao_purgar_commit = ao_purgar_commit
        self._ao_adicionar_ignore_global = ao_adicionar_ignore_global
        self._ao_remover_ignore_global = ao_remover_ignore_global

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(8, 8, 8, 8)
        raiz.setSpacing(5)

        self._estado = QLabel(
            "Carregue os arquivos grandes ou bloqueados do projeto."
        )
        self._estado.setWordWrap(True)
        self._estado.setStyleSheet("font-size:10px; color:#777; padding:2px;")
        raiz.addWidget(self._estado)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setStyleSheet("QScrollArea { background:#0d0d0d; }")
        self._conteudo = QWidget()
        self._linhas = QVBoxLayout(self._conteudo)
        self._linhas.setContentsMargins(2, 2, 2, 2)
        self._linhas.setSpacing(5)
        self._linhas.addStretch(1)
        self._scroll.setWidget(self._conteudo)
        raiz.addWidget(self._scroll, 1)

    def definir_carregando(self):
        self._limpar_linhas()
        self._estado.setText("Verificando índice e commits locais pendentes...")
        self._estado.setStyleSheet("font-size:10px; color:#777; padding:2px;")

    def definir_erro(self, mensagem: str):
        self._limpar_linhas()
        self._estado.setText(mensagem)
        self._estado.setStyleSheet("font-size:10px; color:#e06c75; padding:2px;")

    def definir_arquivos(self, arquivos: list[dict]):
        self._limpar_linhas()
        if not arquivos:
            self._estado.setText("Nenhum arquivo ou pasta bloqueado foi encontrado.")
            self._estado.setStyleSheet("font-size:10px; color:#777; padding:2px;")
            return
        self._estado.setText(
            f"{len(arquivos)} arquivo(s) ou pasta(s) · tamanho calculado em background."
        )
        self._estado.setStyleSheet("font-size:10px; color:#c9d1d9; padding:2px;")
        for arquivo in arquivos:
            self._linhas.insertWidget(
                self._linhas.count() - 1,
                self._criar_linha(arquivo),
            )

    def _limpar_linhas(self):
        while self._linhas.count() > 1:
            item = self._linhas.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _criar_linha(self, arquivo: dict) -> QWidget:
        linha = QWidget()
        linha.setStyleSheet(
            "QWidget { background:#111418; border:1px solid #252a30;"
            " border-radius:4px; }"
        )
        layout = QVBoxLayout(linha)
        layout.setContentsMargins(7, 6, 7, 6)
        layout.setSpacing(4)

        caminho = QLabel(str(arquivo.get("caminho", "")))
        caminho.setTextFormat(Qt.PlainText)
        caminho.setWordWrap(True)
        caminho.setToolTip(str(arquivo.get("caminho", "")))
        caminho.setStyleSheet("font-size:10px; font-weight:bold; color:#c9d1d9;")
        layout.addWidget(caminho)

        motivos = ", ".join(arquivo.get("motivos", [])) or "Bloqueio do Git"
        tamanho = _formatar_tamanho(arquivo.get("tamanho_bytes", 0))
        detalhe = QLabel(f"{motivos} · {tamanho}")
        detalhe.setWordWrap(True)
        detalhe.setStyleSheet("font-size:9px; color:#e5c07b;")
        layout.addWidget(detalhe)

        botoes = QVBoxLayout()
        botoes.setSpacing(3)
        if arquivo.get("no_indice"):
            remover = _botao("Remover do índice Git (manter no disco)")
            remover.setToolTip(
                "Para de rastrear o caminho no Git; não apaga o arquivo do computador."
            )
            remover.clicked.connect(
                lambda _checked=False, item=arquivo: self._ao_remover_indice(item)
            )
            botoes.addWidget(remover)
        if arquivo.get("purgavel"):
            purgar = _botao("Purgar do histórico local pendente")
            purgar.setToolTip(
                "Consolida os commits locais pendentes na base remota e mantém os arquivos no disco."
            )
            purgar.clicked.connect(
                lambda _checked=False, item=arquivo: self._ao_purgar_commit(item)
            )
            botoes.addWidget(purgar)
        if arquivo.get("bloqueado_global"):
            alterar = _botao("Remover do Ignore Global")
            alterar.clicked.connect(
                lambda _checked=False, item=arquivo: self._ao_remover_ignore_global(item)
            )
        else:
            alterar = _botao("Adicionar ao Ignore Global")
            alterar.clicked.connect(
                lambda _checked=False, item=arquivo: self._ao_adicionar_ignore_global(item)
            )
        botoes.addWidget(alterar)
        layout.addLayout(botoes)
        aplicar_tema_widget_tree(linha, tema_global())
        return linha
