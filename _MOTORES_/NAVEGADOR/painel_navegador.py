"""Painel QWidget de navegação, carregado somente quando o usuário o abre."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from PySide6.QtCore import Qt, QUrl, QSettings, QSignalBlocker, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QLabel,
    QHBoxLayout,
    QLineEdit,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QSizePolicy,
    QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from _NUCLEO_.APP.browser_address import is_http_url, resolve_browser_address
from _NUCLEO_.contratos import CapabilityUnavailable
from _MOTORES_.NAVEGADOR.storage import (
    NavegadorStorage,
    resolver_caminho_banco,
)
from _MOTORES_.NAVEGADOR.startpage import gerar_pagina_inicial

_MAX_TEXTO_CONTEXTO = 20_000


class NavegadorPage(QWebEnginePage):
    """Página que limita navegações de nível superior a protocolos web seguros."""

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if not is_main_frame:
            return True
        return url.scheme().lower() in {"http", "https", "about", "data", "blob"}


class PainelNavegador(QWidget):
    """Navegador integrado com perfis normal persistente e anônimo temporário."""

    def __init__(
        self,
        host=None,
        parent=None,
        *,
        appdata_root: str | Path | None = None,
        initial_url: str | None = None,
    ):
        super().__init__(parent)
        self.host = host
        self.setObjectName("painel_navegador")
        self._encerrado = False
        self._textos_contexto: dict[int, str] = {}
        self._urls_sessao_pendentes: list[str] = []

        if appdata_root is None:
            from COMPARTILHADO_.APPDATA import appdata

            appdata_root = appdata.navegador
        self._data_root = Path(appdata_root)
        self._profile_root = self._data_root / "perfil"
        self._cache_root = self._data_root / "cache"
        self._download_root = self._data_root / "downloads"
        for folder in (self._profile_root, self._cache_root, self._download_root):
            folder.mkdir(parents=True, exist_ok=True)
        self._storage = NavegadorStorage(resolver_caminho_banco(self._data_root))
        self._buscador_padrao = self._storage.get_default_search_engine()

        self._normal_profile = QWebEngineProfile("hen-navegador", self)
        self._normal_profile.setPersistentStoragePath(str(self._profile_root))
        self._normal_profile.setCachePath(str(self._cache_root))
        self._normal_profile.setHttpCacheType(
            QWebEngineProfile.HttpCacheType.DiskHttpCache
        )
        self._normal_profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies
        )
        self._normal_profile.downloadRequested.connect(
            lambda download: self._ao_download(download, anonimo=False)
        )

        # Perfil sem nome é off-the-record. Ele permanece apenas em memória e
        # é compartilhado entre as abas anônimas desta instância do painel.
        self._private_profile = QWebEngineProfile(self)
        self._private_profile.setHttpCacheType(
            QWebEngineProfile.HttpCacheType.MemoryHttpCache
        )
        self._private_profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
        )
        idioma = str(
            QSettings("hen", "hen_IDE").value(
                "navegador/idioma", "pt-BR"
            )
        )
        self.definir_idioma(idioma)
        self._private_profile.downloadRequested.connect(
            lambda download: self._ao_download(download, anonimo=True)
        )

        self._montar_interface()
        self._restaurar_sessao(initial_url)
        self.atualizar_tema()

    def _montar_interface(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(4, 4, 4, 4)
        raiz.setSpacing(4)

        self._montar_barra_navegacao(raiz)

        self._abas = QTabWidget()
        self._abas.setTabsClosable(True)
        self._abas.tabCloseRequested.connect(self._fechar_aba)
        self._abas.currentChanged.connect(self._sincronizar_aba_atual)
        raiz.addWidget(self._abas, 1)

        self._status = QLabel()
        self._status.setObjectName("navegador_status")
        self._status.setMaximumHeight(20)
        self._status.setStyleSheet("font-size: 10px; border: none;")
        raiz.addWidget(self._status)

        atalho_nova_aba = QShortcut(QKeySequence("Ctrl+T"), self)
        atalho_nova_aba.setContext(Qt.WidgetWithChildrenShortcut)
        atalho_nova_aba.activated.connect(self._nova_aba_web)
        atalho_anonimo = QShortcut(QKeySequence("Ctrl+Shift+Alt+N"), self)
        atalho_anonimo.setContext(Qt.WidgetWithChildrenShortcut)
        atalho_anonimo.activated.connect(
            lambda: self._nova_aba_web(anonima=True)
        )

    def _montar_barra_navegacao(self, raiz: QVBoxLayout) -> None:
        barra = QWidget(self)
        barra.setObjectName("navegador_barra_endereco")
        self._barra_endereco = barra
        layout = QHBoxLayout(barra)
        layout.setContentsMargins(0, 0, 0, 0)
        self._layout_barra_endereco = layout
        self._botoes_navegacao: dict[str, QToolButton] = {}
        acoes = (
            ("voltar", "‹", "Voltar"),
            ("avancar", "›", "Avançar"),
            ("recarregar", "↻", "Recarregar"),
            ("inicio", "⌂", "Início"),
        )
        for acao, texto, dica in acoes:
            botao = self._criar_botao_navegacao(acao, texto, dica)
            layout.addWidget(botao)

        self._endereco = QLineEdit(barra)
        self._endereco.setObjectName("navegador_endereco")
        self._endereco.setPlaceholderText("Digite um endereço ou pesquise")
        self._endereco.setClearButtonEnabled(True)
        self._endereco.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self._endereco.returnPressed.connect(self._navegar_endereco_digitado)
        layout.addWidget(self._endereco, 1)

        for acao, texto, dica in (
            ("favorito", "☆", "Favoritar página atual"),
            ("nova_aba", "+", "Nova aba"),
            ("anonima", "Anôn.", "Nova aba anônima"),
        ):
            botao = self._criar_botao_navegacao(acao, texto, dica)
            layout.addWidget(botao)

        from COMPARTILHADO_.ajuda import criar_botao_ajuda
        from COMPARTILHADO_.ajuda.conteudos import navegador as _ajuda_navegador

        self._btn_ajuda = criar_botao_ajuda(
            _ajuda_navegador.texto,
            titulo="Como usar o Navegador",
            tooltip="Ajuda — Navegador",
            acao_atalho="navegador::AbrirNavegador",
            parent=barra,
        )
        layout.addWidget(self._btn_ajuda)
        raiz.addWidget(barra)

    def _criar_botao_navegacao(
        self, acao: str, texto: str, dica: str
    ) -> QToolButton:
        botao = QToolButton(self)
        botao.setObjectName(f"navegador_botao_{acao}")
        botao.setText(texto)
        botao.setToolTip(dica)
        botao.setAutoRaise(False)
        botao.setCursor(Qt.CursorShape.PointingHandCursor)
        botao.clicked.connect(
            lambda _checked=False, nome=acao: self.executar_acao(nome)
        )
        self._botoes_navegacao[acao] = botao
        return botao

    @staticmethod
    def _config_ui(chave: str, padrao: int) -> int:
        try:
            from CONFIGURA_.gerenciador_configurar import config_global

            return int(config_global().obter("ui", chave, padrao))
        except (AttributeError, TypeError, ValueError):
            return padrao

    def atualizar_tema(self, _tema=None) -> None:
        """Aplica o tema ativo e as dimensões configuradas para a barra."""
        from CONFIGURA_.gerenciador_tema import tema_global

        tema = tema_global()
        altura = min(64, max(36, self._config_ui("navegador_altura_barra", 44)))
        tamanho_botao = min(
            56, max(32, self._config_ui("navegador_tamanho_botao", 38))
        )
        tamanho_fonte = min(
            20,
            max(
                9,
                self._config_ui(
                    "navegador_tamanho_fonte_botao", 12
                ),
            ),
        )
        espacamento = min(
            16, max(0, self._config_ui("navegador_espacamento", 5))
        )
        fonte = "hen"
        try:
            from CONFIGURA_.gerenciador_configurar import config_global

            fonte = str(config_global().obter("ui", "fonte", "hen"))
        except (AttributeError, TypeError):
            pass

        fundo = tema.cor("interface.fundo_toolbar", "#121212")
        texto = tema.cor("interface.texto", "#EDEEF0")
        texto_fraco = tema.cor("interface.texto_fraco", "#7094A1")
        hover = tema.cor("interface.fundo_item_hover", "#1a2e1a")
        selecionado = tema.cor("interface.fundo_item_selecionado", "#1f3d1f")
        contorno = tema.cor("interface.contorno_ui", "#52616b")
        entrada = tema.cor(
            "interface.inputs", tema.cor("editor.fundo", "#0F1210")
        )
        destaque = tema.cor("interface.texto_destaque", "#4ec994")

        self._barra_endereco.setMinimumHeight(altura)
        self._barra_endereco.setStyleSheet(
            f"QWidget#navegador_barra_endereco {{ background: {fundo}; }}"
        )
        self._layout_barra_endereco.setSpacing(espacamento)
        self._endereco.setMinimumHeight(max(32, altura - 4))
        self._endereco.setStyleSheet(
            "QLineEdit#navegador_endereco {"
            f" background: {entrada}; color: {texto};"
            f" border: 1px solid {contorno}; border-radius: 6px;"
            f" padding: 4px 9px; font-family: '{fonte}';"
            f" font-size: {tamanho_fonte}px; }}"
            "QLineEdit#navegador_endereco:focus {"
            f" border: 1px solid {destaque}; }}"
        )
        for acao, botao in self._botoes_navegacao.items():
            largura = tamanho_botao + (30 if acao == "anonima" else 0)
            botao.setFixedSize(largura, tamanho_botao)
            botao.setStyleSheet(
                "QToolButton {"
                f" background: {fundo}; color: {texto};"
                f" border: 1px solid {contorno}; border-radius: 6px;"
                f" padding: 0 7px; font-family: '{fonte}';"
                f" font-size: {tamanho_fonte}px; }}"
                "QToolButton:hover {"
                f" background: {hover}; border-color: {destaque}; }}"
                "QToolButton:pressed {"
                f" background: {selecionado}; }}"
                "QToolButton:disabled {"
                f" color: {texto_fraco}; }}"
            )

    def _restaurar_sessao(self, initial_url: str | None = None) -> None:
        enderecos = self._storage.load_session()
        if initial_url:
            self._nova_aba_web(endereco=initial_url)
            self._urls_sessao_pendentes = [
                endereco for endereco in enderecos if endereco != initial_url
            ]
            if self._urls_sessao_pendentes:
                QTimer.singleShot(250, self._restaurar_proxima_aba)
            return
        if enderecos:
            for endereco in enderecos:
                self._nova_aba_web(anonima=False, endereco=endereco)
        else:
            self._nova_aba_web(anonima=False)

    def _restaurar_proxima_aba(self) -> None:
        if self._encerrado or not self._urls_sessao_pendentes:
            return
        endereco = self._urls_sessao_pendentes.pop(0)
        self._nova_aba_web(
            anonima=False, endereco=endereco, ativar=False
        )
        self._salvar_sessao()
        if self._urls_sessao_pendentes:
            QTimer.singleShot(180, self._restaurar_proxima_aba)

    def _current_view(self) -> QWebEngineView | None:
        view = self._abas.currentWidget()
        return view if isinstance(view, QWebEngineView) else None

    def view_atual(self) -> QWebEngineView | None:
        return self._current_view()

    def _nova_aba_web(
        self,
        anonima: bool = False,
        endereco: str | None = None,
        *,
        ativar: bool = True,
    ) -> QWebEngineView:
        indice_atual = self._abas.currentIndex()
        view = QWebEngineView()
        view._hen_private = bool(anonima)
        view._hen_profile = (
            self._private_profile if anonima else self._normal_profile
        )
        page = NavegadorPage(view._hen_profile, view)
        view.setPage(page)
        page.urlChanged.connect(
            lambda url, pagina=view: self._ao_mudar_url(pagina, url)
        )
        page.titleChanged.connect(
            lambda titulo, pagina=view: self._atualizar_titulo_aba(pagina, titulo)
        )
        page.loadFinished.connect(
            lambda sucesso, pagina=view: self._ao_carregar(pagina, sucesso)
        )
        indice = self._abas.addTab(view, "Anônima" if anonima else "Nova aba")
        if ativar or indice_atual < 0:
            self._abas.setCurrentIndex(indice)
        else:
            self._abas.setCurrentIndex(indice_atual)
        if endereco:
            view.setUrl(QUrl(endereco))
        else:
            self._mostrar_inicio(view, anonima=anonima)
        if ativar:
            self._sincronizar_aba_atual()
        return view

    def _mostrar_inicio(
        self, view: QWebEngineView, *, anonima: bool | None = None
    ) -> None:
        if anonima is None:
            anonima = bool(getattr(view, "_hen_private", False))
        favoritos = self._storage.get_favorites()
        recentes = [] if anonima else self._storage.recent_unique(8)
        view.setHtml(gerar_pagina_inicial(favoritos, recentes, anonima))

    def _ao_mudar_url(self, view: QWebEngineView, url: QUrl) -> None:
        self._textos_contexto.pop(id(view), None)
        if view is self._current_view():
            self._atualizar_barra_endereco(url.toString())
            self._sincronizar_favorito()

    def _atualizar_titulo_aba(self, view: QWebEngineView, titulo: str) -> None:
        indice = self._abas.indexOf(view)
        if indice < 0:
            return
        nome = (titulo or "").strip() or (
            "Anônima" if view._hen_private else "Nova aba"
        )
        self._abas.setTabText(indice, nome[:36])

    def _ao_carregar(self, view: QWebEngineView, sucesso: bool) -> None:
        if not sucesso:
            return
        url = view.url().toString()
        if is_http_url(url) and not view._hen_private:
            self._storage.record_visit(url, view.title())
            self._salvar_sessao()
        if is_http_url(url):
            # Retido apenas em memória para uma solicitação explícita da IA.
            view.page().toPlainText(
                lambda texto, chave=id(view):
                    self._guardar_texto_contexto(chave, texto)
            )
        if view is self._current_view():
            self._sincronizar_favorito()

    def _guardar_texto_contexto(self, chave: int, texto: str) -> None:
        if not self._encerrado:
            self._textos_contexto[chave] = str(texto or "")[:_MAX_TEXTO_CONTEXTO]

    def _sincronizar_aba_atual(self, *_args) -> None:
        view = self._current_view()
        if view is None:
            self._atualizar_barra_endereco("")
            return
        url = view.url().toString()
        self._atualizar_barra_endereco(url)
        self._sincronizar_favorito()
        atualizar_devtools = getattr(self.host, "vincular_devtools", None)
        if callable(atualizar_devtools):
            atualizar_devtools(view)

    def _atualizar_barra_endereco(self, url: str) -> None:
        texto = url if is_http_url(url) else ""
        if self._endereco.text() == texto:
            return
        bloqueador = QSignalBlocker(self._endereco)
        self._endereco.setText(texto)
        del bloqueador

    def _navegar_endereco_digitado(self) -> None:
        resultado = self.abrir_url(self._endereco.text())
        if isinstance(resultado, CapabilityUnavailable):
            self._status.setText(resultado.message)

    def url_atual(self) -> str:
        view = self._current_view()
        if view is None:
            return ""
        url = view.url().toString()
        return url if is_http_url(url) else ""

    def focar_pagina_ativa(self) -> None:
        view = self._current_view()
        if view is not None:
            view.setFocus()

    def _sincronizar_favorito(self) -> None:
        view = self._current_view()
        url = view.url().toString() if view else ""
        salvo = bool(
            view
            and is_http_url(url)
            and self._storage.is_favorite(url)
        )
        self._botoes_navegacao["favorito"].setText("★" if salvo else "☆")
        self._botoes_navegacao["favorito"].setToolTip(
            "Remover dos favoritos" if salvo else "Favoritar página atual"
        )

    def _alternar_favorito(self) -> None:
        self.salvar_favorito_atual()

    def salvar_favorito_atual(self) -> bool:
        view = self._current_view()
        if view is None:
            return False
        url = view.url().toString()
        if not is_http_url(url):
            return False
        if self._storage.is_favorite(url):
            self._storage.remove_favorite(url)
        else:
            self._storage.add_favorite(url, view.title())
        self._sincronizar_favorito()
        atualizar = getattr(self.host, "atualizar_favoritos", None)
        if callable(atualizar):
            atualizar()
        return True

    def obter_favoritos(self) -> list[dict]:
        return self._storage.get_favorites()

    def remover_favorito(self, url: str) -> bool:
        removido = self._storage.remove_favorite(url)
        self._sincronizar_favorito()
        atualizar = getattr(self.host, "atualizar_favoritos", None)
        if callable(atualizar):
            atualizar()
        return removido

    def favorito_atual(self) -> bool:
        url = self.url_atual()
        return self._storage.is_favorite(url) if url else False

    def executar_acao(self, acao: str) -> None:
        view = self._current_view()
        if acao == "voltar" and view is not None:
            view.back()
        elif acao == "avancar" and view is not None:
            view.forward()
        elif acao == "recarregar" and view is not None:
            view.reload()
        elif acao == "inicio":
            self._abrir_pagina_inicial()
        elif acao == "favorito":
            self._alternar_favorito()
        elif acao == "nova_aba":
            self._nova_aba_web()
            self._focar_omnibox()
        elif acao == "anonima":
            self._nova_aba_web(anonima=True)
            self._focar_omnibox()
        elif acao == "devtools":
            callback = getattr(self.host, "alternar_devtools", None)
            if callable(callback):
                callback(True)

    def _focar_omnibox(self) -> None:
        self._endereco.setFocus()
        self._endereco.selectAll()

    def obter_buscador_padrao(self) -> str:
        return self._storage.get_default_search_engine()

    def definir_buscador_padrao(self, buscador: str) -> bool:
        atualizado = self._storage.set_default_search_engine(buscador)
        if atualizado:
            self._buscador_padrao = buscador
        return atualizado

    def definir_idioma(self, idioma: str) -> bool:
        perfis = (self._normal_profile, self._private_profile)
        aplicou = False
        for perfil in perfis:
            definir = getattr(perfil, "setHttpAcceptLanguage", None)
            if callable(definir):
                definir(idioma)
                aplicou = True
        return aplicou

    def abrir_url(
        self, url: str, nova_aba: bool = False
    ) -> None | CapabilityUnavailable:
        target = resolve_browser_address(
            url,
            self._storage.get_default_search_engine(),
            search_if_invalid=True,
        )
        if target is None:
            return CapabilityUnavailable(
                "abrir_url", "Digite um endereço HTTP(S) válido."
            )
        view = self._nova_aba_web() if nova_aba else self._current_view()
        if view is None:
            view = self._nova_aba_web()
        view.setUrl(QUrl(target))
        view.setFocus()
        return None

    def _abrir_pagina_inicial(self) -> None:
        view = self._current_view()
        if view is None:
            view = self._nova_aba_web()
        self._mostrar_inicio(view)

    def _fechar_aba(self, indice: int) -> None:
        if self._abas.count() <= 1:
            return
        view = self._abas.widget(indice)
        if isinstance(view, QWebEngineView):
            self._textos_contexto.pop(id(view), None)
            view.stop()
        self._abas.removeTab(indice)
        view.deleteLater()
        self._salvar_sessao()

    def _salvar_sessao(self) -> None:
        enderecos = []
        for indice in range(self._abas.count()):
            view = self._abas.widget(indice)
            if (
                isinstance(view, QWebEngineView)
                and not view._hen_private
                and is_http_url(view.url().toString())
            ):
                enderecos.append(view.url().toString())
        for endereco in self._urls_sessao_pendentes:
            if endereco not in enderecos:
                enderecos.append(endereco)
        self._storage.save_session(enderecos)

    def _ao_download(self, download, *, anonimo: bool) -> None:
        if anonimo:
            download.cancel()
            self._status.setText("Downloads são bloqueados em abas anônimas.")
            return
        nome = Path(download.downloadFileName()).name
        if not nome:
            nome = "download"
        download.setDownloadDirectory(str(self._download_root))
        download.setDownloadFileName(nome)
        download.accept()

    def obter_contexto_pagina_ativa(self) -> Mapping[str, str] | CapabilityUnavailable:
        """Entrega metadados e texto selecionado somente após chamada explícita."""
        view = self._current_view()
        if view is None or not is_http_url(view.url().toString()):
            return CapabilityUnavailable(
                "obter_contexto_pagina_ativa",
                "A aba ativa não contém uma página HTTP(S).",
            )
        page = view.page()
        selected = page.selectedText().strip()
        text = selected or self._textos_contexto.get(id(view), "")
        return {
            "url": view.url().toString(),
            "titulo": view.title().strip(),
            "conteudo_texto": text[:_MAX_TEXTO_CONTEXTO],
        }

    def encerrar(self) -> None:
        if self._encerrado:
            return
        self._salvar_sessao()
        self._storage.close()
        self._encerrado = True
