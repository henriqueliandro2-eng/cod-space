# 📁 _MOTORES_/Git/git_terminal.py
"""
📁 _MOTORES_/Git/git_terminal.py
Terminal global do GitHub.
Compartilhado entre todas as telas do painel Git.
Nunca é limpo durante a sessão.
"""
from datetime import datetime
from PySide6.QtWidgets import QTextEdit, QPushButton
from CONFIGURA_.gerenciador_tema import tema_global
from CONFIGURA_ import COR_INFO, COR_SEPARADOR, FONTE_MONO
from _MOTORES_.TRADUTOR import traduzir
from LOG_.log import log

_ARQ = "git_terminal.py"

class GitTerminal(QTextEdit):
    """
    Terminal de log do painel Git.
    Lê cores de painel_git.terminal_* no thema.json.
    Suporta hot-reload via atualizar_tema().
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMinimumHeight(120)
        self.setMaximumHeight(160)
        self._callback_acao = None
        self._callback_cancelar = None
        self._acao_recuperacao = QPushButton(self)
        self._acao_recuperacao.setFixedHeight(24)
        self._acao_recuperacao.hide()
        self._acao_recuperacao.clicked.connect(self._executar_acao)
        self._btn_cancelar = QPushButton("Cancelar", self)
        self._btn_cancelar.setFixedSize(76, 24)
        self._btn_cancelar.hide()
        self._btn_cancelar.clicked.connect(self._executar_cancelamento)
        self._aplicar_estilo()
        log.ok(_ARQ, "__init__", "GitTerminal pronto — tradução ativa via COMPARTILHADO_.TRADUZIR")

    # ──────────────────────────────────────────────────────────────
    # Tema
    # ──────────────────────────────────────────────────────────────

    def _c(self, chave: str, fallback: str) -> str:
        caminhos_interface = {
            "terminal_fundo": "interface.fundo_painel",
            "terminal_texto": "interface.texto",
            "terminal_borda": "interface.borda",
            "terminal_hora": "interface.texto_fraco",
        }
        tema = tema_global()
        caminho = caminhos_interface.get(chave)
        if caminho:
            fallback = tema.cor(caminho, fallback)
        return tema.cor(f"painel_git.{chave}", fallback)

    def _aplicar_estilo(self):
        fundo = self._c("terminal_fundo", "#0b0f14")
        texto = self._c("terminal_texto", "#8fb3d9")
        borda = self._c("terminal_borda", "#222222")
        fundo_botao = tema_global().cor(
            "interface.botao_padrao_fundo", "#1a3a1a"
        )
        texto_botao = tema_global().cor(
            "interface.botao_padrao_texto", "#4ec994"
        )
        hover_botao = tema_global().cor(
            "interface.fundo_item_selecionado", "#1f3d1f"
        )
        texto_fraco = tema_global().cor(
            "interface.texto_desativado",
            tema_global().cor("interface.texto_fraco", "#777777"),
        )
        erro = tema_global().cor("editor.erro", "#d34a4a")
        fundo_cancelar = tema_global().cor("interface.fundo_painel", "#f5f5f5")
        texto_cancelar = tema_global().cor("interface.texto", "#222222")
        hover_cancelar = tema_global().cor(
            "interface.fundo_item_hover", "#e8e8e8"
        )

        self.setStyleSheet(f"""
            QTextEdit {{
                background: {fundo};
                color: {texto};
                border: 1px solid {borda};
                border-top: 1px solid {borda};
                font-size: 10px;
                font-family: Consolas, monospace;
                padding: 4px 6px;
            }}
        """)
        self._acao_recuperacao.setStyleSheet(f"""
            QPushButton {{
                background: {fundo_botao};
                color: {texto_botao};
                border: 1px solid {borda};
                border-radius: 3px;
                padding: 2px 8px;
                text-align: left;
                font-size: 10px;
            }}
            QPushButton:hover {{ background: {hover_botao}; }}
            QPushButton:disabled {{ color: {texto_fraco}; }}
        """)
        self._btn_cancelar.setStyleSheet(f"""
            QPushButton {{
                background:{fundo_cancelar}; color:{erro};
                border:1px solid {erro}; border-radius:3px;
                padding:2px 8px; text-align:center; font-size:10px;
            }}
            QPushButton:hover {{ background:{hover_cancelar}; }}
            QPushButton:disabled {{ color:{texto_fraco}; }}
        """)

    def atualizar_tema(self, tema: dict = None):
        """Chamado pelo hot-reload do gerenciador_tema."""
        self._aplicar_estilo()

    # ──────────────────────────────────────────────────────────────
    # Escrita de mensagens
    # ──────────────────────────────────────────────────────────────

    def _escrever(self, icone: str, mensagem: str, cor: str = None):
        # A ação pertence ao erro mais recente; qualquer mensagem nova a invalida.
        self.limpar_acao_recuperacao()
        hora     = datetime.now().strftime("%H:%M")
        cor_hora = self._c("terminal_hora",  "#3d5a73")
        cor_txt  = cor or self._c("terminal_texto", "#8fb3d9")
        mensagem = traduzir(mensagem, contexto="GITS")
        self.append(
            f'<span style="color:{cor_hora};">{hora}</span> '
            f'<span style="color:{cor_txt};">{icone} {mensagem}</span>'
        )
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def mostrar_acao_recuperacao(self, texto: str, callback):
        """Mostra um botão contextual dentro do terminal Git."""
        if not callable(callback):
            return
        self._callback_acao = callback
        self._acao_recuperacao.setText(texto)
        self._acao_recuperacao.show()
        self._atualizar_margens_acoes()
        self._posicionar_acao_recuperacao()

    def limpar_acao_recuperacao(self):
        self._callback_acao = None
        if hasattr(self, "_acao_recuperacao"):
            self._acao_recuperacao.hide()
            self._atualizar_margens_acoes()

    def mostrar_cancelar(self, callback):
        """Exibe o controle para interromper a operação Git em andamento."""
        if not callable(callback):
            return
        self._callback_cancelar = callback
        self._btn_cancelar.show()
        self._atualizar_margens_acoes()
        self._posicionar_acoes()

    def limpar_cancelar(self):
        self._callback_cancelar = None
        if hasattr(self, "_btn_cancelar"):
            self._btn_cancelar.hide()
            self._atualizar_margens_acoes()

    def _atualizar_margens_acoes(self):
        ativos = (
            getattr(self, "_btn_cancelar", None) is not None
            and not self._btn_cancelar.isHidden()
        ) or (
            getattr(self, "_acao_recuperacao", None) is not None
            and not self._acao_recuperacao.isHidden()
        )
        self.setViewportMargins(0, 0, 0, 30 if ativos else 0)

    def _posicionar_acao_recuperacao(self):
        if self._acao_recuperacao.isHidden():
            return
        margem = 6
        altura = self._acao_recuperacao.height()
        inicio = 88 if not self._btn_cancelar.isHidden() else margem
        self._acao_recuperacao.setGeometry(
            inicio,
            max(0, self.height() - altura - margem),
            max(0, self.width() - inicio - margem),
            altura,
        )
        self._acao_recuperacao.raise_()

    def _posicionar_acoes(self):
        if not self._btn_cancelar.isHidden():
            margem = 6
            altura = self._btn_cancelar.height()
            self._btn_cancelar.setGeometry(
                margem,
                max(0, self.height() - altura - margem),
                self._btn_cancelar.width(),
                altura,
            )
            self._btn_cancelar.raise_()
        self._posicionar_acao_recuperacao()

    def _executar_acao(self, _checked=False):
        callback = self._callback_acao
        if callback:
            try:
                callback()
            except Exception:
                log.excecao(
                    _ARQ, "_executar_acao", "falha na ação de recuperação"
                )

    def _executar_cancelamento(self, _checked=False):
        callback = self._callback_cancelar
        if callback:
            try:
                callback()
            except RuntimeError:
                log.aviso(
                    _ARQ,
                    "_executar_cancelamento",
                    "widget destruído ao solicitar cancelamento",
                )
            except Exception:
                log.excecao(
                    _ARQ,
                    "_executar_cancelamento",
                    "falha ao solicitar cancelamento",
                )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._posicionar_acoes()

    # ──────────────────────────────────────────────────────────────
    # API de log
    # ──────────────────────────────────────────────────────────────

    def info(self, mensagem: str):
        self._escrever("ℹ", mensagem)

    def ok(self, mensagem: str):
        cor_ok = tema_global().cor("editor.sucesso", "#4ec994")
        self._escrever("✓", mensagem, cor_ok)

    def aviso(self, mensagem: str):
        cor_aviso = tema_global().cor("editor.aviso", "#e5c07b")
        self._escrever("⚠", mensagem, cor_aviso)

    def erro(self, mensagem: str):
        cor_erro = tema_global().cor("editor.erro", "#e06c75")
        self._escrever("✖", mensagem, cor_erro)

    def git(self, comando: str, resultado: str = ""):
        """Mostra um comando git executado — útil para debug."""
        cor_cmd = tema_global().cor("editor.info", COR_INFO)
        self._escrever("$", f"git {comando}", cor_cmd)
        if resultado:
            self._escrever(" ", resultado)

    def separador(self):
        """Linha divisória visual no terminal."""
        hora     = datetime.now().strftime("%H:%M")
        cor_hora = self._c("terminal_hora", "#3d5a73")
        cor_sep  = tema_global().cor("interface.borda", COR_SEPARADOR)
        self.append(
            f'<span style="color:{cor_hora};">{hora}</span> '
            f'<span style="color:{cor_sep};">────────────────</span>'
        )
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    # ──────────────────────────────────────────────────────────────
    # Mensagens de estado do painel Git
    # ──────────────────────────────────────────────────────────────

    def sistema_iniciado(self):
        self.info("GitHub iniciado")
        self.info("Aguardando login")

    def ja_logado(self, nome: str = ""):
        self.ok("Sessão ativa")
        if nome:
            self.ok(f"Conectado como @{nome}")

    def projeto_reconhecido(self, nome_projeto: str = ""):
        if nome_projeto:
            self.info(f"Projeto: {nome_projeto}")
        self.info("Clique em 'Criar Repositório' para publicar no GitHub")

    def sem_projeto(self):
        self.info("Nenhum projeto aberto")
        self.info("Crie ou abra um projeto para começar")

    def solicitando_codigo(self):
        self.info("Solicitando autorização...")

    def codigo_recebido(self, codigo: str):
        self.info(f"Código: {codigo}")
        self.info("Abra github.com/login/device")

    def aguardando_confirmacao(self):
        self.info("Aguardando confirmação...")

    def github_nao_confirmou(self):
        self.info("Ainda aguardando confirmação...")

    def github_pediu_espera(self):
        self.aviso("GitHub pediu para reduzir a frequência de consulta")

    def login_concluido(self, nome: str):
        self.ok("Login concluído")
        self.ok(f"Conectado como @{nome}")

    def codigo_expirado(self):
        self.erro("Código expirado — clique em Entrar novamente")

    def login_cancelado(self):
        self.aviso("Login cancelado")

    def git_nao_instalado(self):
        self.info("Git não encontrado")
        self.info("Instalando Git...")

    def git_instalado(self):
        self.ok("Git instalado com sucesso")

    def conta_conectada(self):
        self.ok("Conta conectada")
        self.info("Nenhum projeto aberto")

    def publicando_projeto(self):
        self.info("Publicando projeto no GitHub...")

    def projeto_publicado(self):
        self.ok("Projeto publicado no GitHub")
        self.ok("Agora você pode usar Push/Pull normalmente")

    def versao_incrementada(self, versao: str):
        self.ok(f"Versão atualizada para {versao}")

    def branch_trocada(self, nome: str):
        self.ok(f"Branch: {nome}")

    def stash_guardado(self):
        self.ok("Alterações guardadas no stash")
        self.info("Use 'Aplicar' na aba Stash para recuperar")

    def conflito_detectado(self):
        self.erro("Conflito detectado — resolva manualmente e faça commit")
