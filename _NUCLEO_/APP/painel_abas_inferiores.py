"""Container do núcleo para os painéis inferiores opcionais da IDE."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from CONFIGURA_ import BordaCompleta
from CONFIGURA_.gerenciador_tema import tema_global
from _NUCLEO_.contratos import CapabilityUnavailable, GitHost


class _BotaoAbaInferior(QPushButton):
    """Botão de navegação de um painel inferior."""

    def __init__(
        self,
        titulo: str,
        icone: str,
        parent=None,
        *,
        titulo_exibicao: str | None = None,
    ):
        super().__init__(parent)
        self._titulo = titulo
        self._icone = icone
        titulo_exibicao = titulo_exibicao or titulo
        self.setProperty("ativa", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIcon(icone_tema(icone))
        self.setText(titulo_exibicao)
        self.setIconSize(QSize(16, 16))
        self.atualizar_tema()

        metrics = QFontMetrics(self.font())
        self.setMinimumWidth(metrics.horizontalAdvance(titulo_exibicao) + 44)

    def atualizar_tema(self) -> None:
        tema = tema_global()
        texto_inativo = tema.cor("interface.texto_fraco", "#7094A1")
        texto_ativo = tema.cor("interface.texto", "#FF4D9D")
        fundo_ativo = tema.cor("interface.fundo_aba_ativa", "#1a1f2e")
        fundo_inativo = tema.cor("interface.fundo_aba_inativa", "#1b242d")
        self.setIcon(icone_tema(self._icone))
        self.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent;
                color: {texto_inativo};
                border: none;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                padding: 4px 10px;
                text-align: left;
            }}
            QPushButton[ativa="true"] {{
                color: {texto_ativo};
                background: {fundo_ativo};
            }}
            QPushButton:hover {{
                background: {fundo_inativo};
            }}
            """
        )


class PainelAbasInferiores(QWidget):
    """Hospeda abas inferiores sem depender do motor GITS.

    ``paineis`` contém pares ``(título, ícone, widget)`` apenas para motores
    habilitados no perfil. A composição não importa nem instancia motores.
    """

    push_realizado = Signal()
    commit_realizado = Signal()
    abrir_executavel_config = Signal(str)

    def __init__(
        self,
        paineis: list[tuple[str, str, QWidget]],
        *,
        painel_git: QWidget | None = None,
        painel_executavel: QWidget | None = None,
        host_git: GitHost | None = None,
        rotulos_exibicao: dict[str, str] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._paineis = list(paineis)
        self._painel_git = painel_git
        self._painel_executavel = painel_executavel
        self._host_git = host_git
        self._rotulos_exibicao = dict(rotulos_exibicao or {})
        self._projeto: str | None = None
        self._arquivo_ativo: str | None = None
        self._botoes: list[_BotaoAbaInferior] = []
        self._indices: dict[str, int] = {}
        self._fabricas_lazy: dict[str, object] = {}
        self._fabricas_em_carga: set[str] = set()

        self._construir()

    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        barra = QWidget(self)
        barra.setObjectName("barra_abas_inferiores")
        barra.setStyleSheet(
            "QWidget#barra_abas_inferiores { background: transparent; }"
        )
        layout_barra = QHBoxLayout(barra)
        layout_barra.setContentsMargins(0, 4, 0, 0)
        layout_barra.setSpacing(2)
        raiz.addWidget(barra)

        from COMPARTILHADO_.ajuda import criar_botao_ajuda
        from COMPARTILHADO_.ajuda.conteudos import (
            painel_inferior as _ajuda_painel_inferior,
        )
        self._btn_ajuda = criar_botao_ajuda(
            _ajuda_painel_inferior.texto,
            titulo="Como usar os painéis inferiores",
            tooltip="Ajuda — painéis inferiores",
            acao_atalho="ide::AlternarPainelGit",
            parent=barra,
        )

        self._pilha = QStackedWidget(self)
        raiz.addWidget(self._pilha, 1)

        if not self._paineis:
            aviso = QLabel(
                "Nenhum painel inferior está ativo neste perfil.", self
            )
            aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
            aviso.setStyleSheet("color: #9aa5a0; padding: 12px;")
            self._pilha.addWidget(aviso)
            barra.hide()
            return

        for indice, (titulo, nome_icone, widget) in enumerate(self._paineis):
            self._indices[titulo] = indice
            self._pilha.addWidget(widget)
            botao = _BotaoAbaInferior(
                titulo,
                nome_icone,
                barra,
                titulo_exibicao=self._rotulos_exibicao.get(titulo, titulo),
            )
            botao.clicked.connect(
                lambda _checked=False, destino=indice: self._trocar(destino)
            )
            layout_barra.addWidget(botao)
            self._botoes.append(botao)

        layout_barra.addStretch(1)
        layout_barra.addWidget(self._btn_ajuda)

        def obter_aba_ativa():
            for botao in self._botoes:
                if botao.property("ativa") == "true":
                    posicao = botao.mapTo(self, QPoint(0, 0))
                    return QRect(
                        posicao.x(),
                        posicao.y(),
                        botao.width(),
                        botao.height(),
                    )
            return None

        self._borda_completa = BordaCompleta.criar(self, obter_aba_ativa)

        for titulo, _icone, widget in self._paineis:
            self._conectar_sinais_painel(titulo, widget)

        # Mantém o primeiro placeholder leve até o event loop ficar disponível.
        self._trocar(0, carregar=False)

    @property
    def disponivel(self) -> bool:
        return bool(
            self._painel_git is not None
            and getattr(self._painel_git, "disponivel", True)
        )

    @property
    def executavel(self):
        return self._painel_executavel

    @property
    def git(self):
        return self._painel_git

    def set_projeto(self, caminho: str | None) -> None:
        self._projeto = caminho or None
        for titulo, _icone, widget in self._paineis:
            if titulo == "HenTree":
                continue
            setter = getattr(widget, "set_projeto", None)
            if callable(setter):
                setter(caminho)

    def set_arquivo_ativo(self, caminho_arquivo: str) -> None:
        self._arquivo_ativo = caminho_arquivo or None
        setter = getattr(self._painel_git, "set_arquivo_ativo", None)
        if callable(setter):
            setter(caminho_arquivo)

    def registrar_fabrica_lazy(self, titulo: str, fabrica) -> None:
        """Registra a criação do painel para o primeiro acesso à sua aba."""
        if titulo not in self._indices:
            raise ValueError(f"A aba {titulo!r} não foi registrada.")
        if not callable(fabrica):
            raise TypeError("A fábrica do painel deve ser chamável.")
        self._fabricas_lazy[titulo] = fabrica

    def carregar_aba_atual(self) -> bool:
        """Materializa a aba atual quando ela foi registrada como lazy."""
        return self._carregar_painel_lazy(self._pilha.currentIndex())

    def _conectar_sinais_painel(self, titulo: str, widget: QWidget) -> None:
        if titulo == "Git":
            for nome_sinal, destino in (
                ("commit_realizado", self.commit_realizado),
                ("push_realizado", self.push_realizado),
            ):
                sinal = getattr(widget, nome_sinal, None)
                if sinal is not None and callable(getattr(sinal, "connect", None)):
                    sinal.connect(destino)
        elif titulo == "Executável":
            sinal = getattr(widget, "abrir_executavel_config", None)
            if sinal is not None and callable(getattr(sinal, "connect", None)):
                sinal.connect(self.abrir_executavel_config)

    def substituir_painel(self, titulo: str, widget: QWidget) -> None:
        """Troca um placeholder por seu widget real sem mudar a ordem das abas."""
        indice = self._indices.get(titulo)
        if indice is None:
            raise ValueError(f"A aba {titulo!r} não foi registrada.")
        if not isinstance(widget, QWidget):
            raise TypeError(f"O painel {titulo!r} precisa ser um QWidget.")
        _titulo, icone, anterior = self._paineis[indice]
        if anterior is widget:
            return

        era_atual = self._pilha.currentIndex() == indice
        self._pilha.removeWidget(anterior)
        self._pilha.insertWidget(indice, widget)
        self._paineis[indice] = (titulo, icone, widget)
        if titulo == "Git":
            self._painel_git = widget
        elif titulo == "Executável":
            self._painel_executavel = widget
        self._conectar_sinais_painel(titulo, widget)

        if titulo != "HenTree":
            setter = getattr(widget, "set_projeto", None)
            if callable(setter):
                setter(self._projeto)
        if titulo == "Git" and self._arquivo_ativo:
            setter = getattr(widget, "set_arquivo_ativo", None)
            if callable(setter):
                setter(self._arquivo_ativo)
        if era_atual:
            self._pilha.setCurrentIndex(indice)
        anterior.deleteLater()

    def _carregar_painel_lazy(self, indice: int) -> bool:
        if indice < 0 or indice >= len(self._paineis):
            return False
        titulo = self._paineis[indice][0]
        fabrica = self._fabricas_lazy.get(titulo)
        if fabrica is None:
            return True
        if titulo in self._fabricas_em_carga:
            return False

        self._fabricas_em_carga.add(titulo)
        try:
            widget = fabrica()
            self.substituir_painel(titulo, widget)
            self._fabricas_lazy.pop(titulo, None)
            return True
        except Exception as exc:
            from LOG_.log import log
            log.erro(
                "painel_abas_inferiores.py",
                "_carregar_painel_lazy",
                f"falha ao carregar {titulo}: {exc!r}",
            )
            placeholder = self._pilha.widget(indice)
            set_text = getattr(placeholder, "setText", None)
            if callable(set_text):
                set_text(
                    f"Não foi possível carregar {titulo}.\n"
                    "Selecione a aba novamente para tentar de novo."
                )
            return False
        finally:
            self._fabricas_em_carga.discard(titulo)

    def atualizar_git(self):
        if not self.disponivel:
            return CapabilityUnavailable(
                "refresh_git", "O motor GITS está desativado ou indisponível."
            )
        atualizar = getattr(self._painel_git, "atualizar_git", None)
        if callable(atualizar):
            return atualizar()
        setter = getattr(self._painel_git, "set_projeto", None)
        if callable(setter) and self._projeto:
            setter(self._projeto)
            return None
        return CapabilityUnavailable(
            "refresh_git", "O painel Git não oferece atualização neste contexto."
        )

    def mostrar_executavel(self):
        indice = self._indices.get("Executável")
        if indice is None:
            return CapabilityUnavailable(
                "EXECUTAVEL", "A aba do executável não foi registrada."
            )
        if self._painel_executavel is None and "Executável" not in self._fabricas_lazy:
            return CapabilityUnavailable(
                "EXECUTAVEL",
                "O motor EXECUTAVEL está desativado ou indisponível no perfil ativo.",
            )
        if not self._carregar_painel_lazy(indice):
            return CapabilityUnavailable(
                "EXECUTAVEL", "O painel EXECUTAVEL não pôde ser carregado."
            )
        self._trocar(indice, carregar=False)
        if self._painel_executavel is None:
            return CapabilityUnavailable(
                "EXECUTAVEL", "O painel EXECUTAVEL não está disponível."
            )
        return None

    def mostrar_git(self):
        if not self.disponivel:
            return CapabilityUnavailable(
                "GITS", "O motor GITS está desativado ou indisponível."
            )
        indice = self._indices.get("Git")
        if indice is None:
            return CapabilityUnavailable("GITS", "A aba Git não foi registrada.")
        self._trocar(indice)
        return None

    def abrir_conta_token(self):
        """Mostra a aba Git e direciona para a entrada de token."""
        resultado = self.mostrar_git()
        if isinstance(resultado, CapabilityUnavailable):
            return resultado
        abrir = getattr(self._painel_git, "abrir_conta_token", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_github_account",
                "A tela de conta/token do Git não está disponível.",
            )
        abrir()
        return None

    def _trocar(self, indice: int, *, carregar: bool = True) -> None:
        if indice < 0 or indice >= self._pilha.count():
            return
        indice_anterior = self._pilha.currentIndex()
        painel_anterior = self._pilha.widget(indice_anterior)
        if carregar:
            self._carregar_painel_lazy(indice)
        painel_novo = self._pilha.widget(indice)
        if (
            painel_anterior is self._painel_git
            and painel_novo is not self._painel_git
            and self._host_git is not None
        ):
            resultado = self._host_git.set_staging_mode(False)
            if isinstance(resultado, CapabilityUnavailable):
                from LOG_.log import log
                log.aviso(
                    "painel_abas_inferiores.py", "_trocar", resultado.message
                )

        self._pilha.setCurrentIndex(indice)
        for i, botao in enumerate(self._botoes):
            botao.setProperty("ativa", "true" if i == indice else "false")
            botao.style().unpolish(botao)
            botao.style().polish(botao)
            botao.update()

    def atualizar_tema(self, tema: dict | None = None) -> None:
        for botao in self._botoes:
            botao.atualizar_tema()
        for _titulo, _icone, widget in self._paineis:
            atualizar = getattr(widget, "atualizar_tema", None)
            if callable(atualizar):
                try:
                    atualizar(tema)
                except TypeError:
                    atualizar()
        if hasattr(self, "_borda_completa"):
            self._borda_completa.update()

    def atualizar_borda(
        self,
        cor: str,
        larg: int,
        estilo: str,
        raio: int = 8,
        sem_topo: bool = True,
        sem_direita: bool = False,
    ) -> None:
        if hasattr(self, "_borda_completa"):
            self._borda_completa.atualizar(cor, larg, estilo)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_borda_completa"):
            self._borda_completa.setGeometry(self.rect())
            self._borda_completa.raise_()
