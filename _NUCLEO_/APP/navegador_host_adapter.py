"""Adaptador da MainWindow para o contrato opcional NavegadorHost."""

from __future__ import annotations

import os
import shlex

from COMPARTILHADO_.THREAD.diagnostico_workers import event
from _NUCLEO_.APP.browser_address import resolve_browser_address
from _NUCLEO_.contratos import CapabilityUnavailable, EditorActionResult


class LegacyMainWindowNavegadorHost:
    """Carrega o navegador sob demanda e o hospeda nas abas centrais."""

    def __init__(self, window: object):
        self._window = window
        self._painel = None
        self._terminal_navegador = None
        self._barra_oculta_por_navegador = False
        self._encerrado = False
        self._abertura_agendada = False
        self._url_abertura_pendente: tuple[str, bool] | None = None

    def _motor_ativo(self) -> bool:
        loader = getattr(self._window, "_motor_loader", None)
        consultar = getattr(loader, "motor_ativo", None)
        if not callable(consultar):
            return False
        try:
            return bool(consultar("NAVEGADOR"))
        except (KeyError, ValueError):
            return False

    def show_status(
        self, mensagem: str, timeout_ms: int = 0
    ) -> EditorActionResult:
        barra = getattr(self._window, "statusBar", None)
        if not callable(barra):
            return CapabilityUnavailable(
                "show_status", "A janela não oferece uma barra de status."
            )
        try:
            if timeout_ms:
                barra().showMessage(mensagem, timeout_ms)
            else:
                barra().showMessage(mensagem)
        except (AttributeError, RuntimeError, TypeError) as exc:
            return CapabilityUnavailable(
                "show_status", f"Não foi possível apresentar a mensagem: {exc}"
            )
        return None

    def _criar_painel(self, initial_url: str | None = None):
        if self._painel is not None:
            try:
                self._painel.objectName()
                return self._painel
            except RuntimeError:
                self._painel = None
        loader = getattr(self._window, "_motor_loader", None)
        carregar = getattr(loader, "carregar_modulo", None)
        if not callable(carregar):
            raise RuntimeError("O carregador de motores não está disponível.")
        self._configurar_idioma_chromium()
        modulo = carregar("NAVEGADOR", "painel_navegador")
        painel = modulo.PainelNavegador(
            host=self, initial_url=initial_url
        )
        painel.setObjectName("painel_navegador")
        painel.destroyed.connect(
            lambda *_args, widget=painel: self._ao_destruir_painel(widget)
        )
        self._painel = painel
        tabs = getattr(self._window, "tabs", None)
        aba_fechada = getattr(tabs, "aba_fechada", None)
        conectar = getattr(aba_fechada, "connect", None)
        if callable(conectar):
            conectar(self._ao_fechar_aba)
        return painel

    def _ao_destruir_painel(self, widget=None) -> None:
        if widget is self._painel:
            self._painel = None

    def _ao_fechar_aba(self, widget) -> None:
        if widget is self._painel:
            terminal_tabs = getattr(self._window, "terminal_tabs", None)
            fechar_terminal = getattr(
                terminal_tabs, "fechar_aba_navegador", None
            )
            if callable(fechar_terminal):
                fechar_terminal()
            self._painel = None
            self._terminal_navegador = None

    @staticmethod
    def _configurar_idioma_chromium() -> None:
        """Define o locale do Chromium antes da primeira página WebEngine."""
        try:
            from PySide6.QtCore import QSettings

            idioma = str(
                QSettings("hen", "hen_IDE").value(
                    "navegador/idioma", "pt-BR"
                )
            )
        except (ImportError, RuntimeError, TypeError):
            idioma = "pt-BR"
        flags = shlex.split(
            os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        )
        flags = [flag for flag in flags if not flag.startswith("--lang=")]
        flags.append(f"--lang={idioma}")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = shlex.join(flags)

    def _abrir_terminal_navegador(self, secao: str = "devtools"):
        terminal_tabs = getattr(self._window, "terminal_tabs", None)
        abrir = getattr(terminal_tabs, "abrir_aba_navegador", None)
        if not callable(abrir):
            return None
        painel = abrir(self._painel, secao=secao)
        if painel is None:
            return None
        self._terminal_navegador = painel
        mostrar = getattr(terminal_tabs, "show", None)
        if callable(mostrar):
            mostrar()
        splitter = getattr(self._window, "_splitter_col2", None)
        if splitter is not None:
            tamanhos = splitter.sizes()
            if len(tamanhos) > 1 and tamanhos[1] < 120:
                total = max(
                    sum(tamanhos),
                    splitter.height(),
                    getattr(self._window, "height", lambda: 0)() - 220,
                    500,
                )
                splitter.setSizes(
                    [int(total * 0.66), int(total * 0.34)]
                )
        return painel

    def atualizar_favoritos(self, *, focar: bool = False) -> None:
        if self._terminal_navegador is None and not focar:
            return
        secao_atual = getattr(
            self._terminal_navegador, "secao_atual", "devtools"
        )
        painel_terminal = self._abrir_terminal_navegador(
            "favoritos" if focar else secao_atual
        )
        if painel_terminal is not None:
            atualizar = getattr(painel_terminal, "atualizar_favoritos", None)
            if callable(atualizar):
                atualizar()
            if focar:
                selecionar = getattr(painel_terminal, "focar_favoritos", None)
                if callable(selecionar):
                    selecionar()

    def vincular_devtools(self, view) -> None:
        terminal = self._terminal_navegador
        vincular = getattr(terminal, "vincular_pagina", None)
        if callable(vincular):
            vincular(view)

    def executar_acao(self, acao: str) -> None:
        executar = getattr(self._painel, "executar_acao", None)
        if not callable(executar):
            self.show_status("Abra uma página no navegador primeiro.", 4000)
            return
        executar(acao)

    def alternar_devtools(self, mostrar: bool) -> None:
        terminal = self._abrir_terminal_navegador(
            "devtools" if mostrar else "favoritos"
        )
        if terminal is None:
            self.show_status(
                "Não foi possível abrir as ferramentas do navegador.", 5000
            )
            return
        self.vincular_devtools(
            getattr(self._painel, "view_atual", lambda: None)()
        )

    def focar_omnibox(self) -> None:
        campo = getattr(self._painel, "_endereco", None)
        if campo is not None:
            campo.setFocus()
            campo.selectAll()

    def abrir_ou_focar(self) -> EditorActionResult:
        """Abre/reutiliza a aba central e foca a barra de endereço."""
        if not self._motor_ativo():
            mensagem = "O motor NAVEGADOR está desativado no perfil ativo."
            self.show_status(mensagem, 5000)
            return CapabilityUnavailable("abrir_ou_focar", mensagem)

        try:
            painel = self._criar_painel()
            abas = getattr(self._window, "tabs", None)
            hospedar = getattr(abas, "abrir_aba_navegador", None)
            if not callable(hospedar):
                raise RuntimeError("As abas centrais não estão disponíveis.")
            hospedar(painel)
            self.sincronizar_aba_ativa()
            self.focar_omnibox()
            return None
        except Exception as exc:
            mensagem = f"O navegador não pôde ser aberto: {exc}"
            self.show_status(mensagem, 5000)
            return CapabilityUnavailable("abrir_ou_focar", mensagem)

    def aba_ativa(self) -> bool:
        tabs = getattr(self._window, "tabs", None)
        atual = getattr(tabs, "currentWidget", None)
        return (
            callable(atual)
            and atual() is self._painel
            and self._painel is not None
        )

    def sincronizar_aba_ativa(self, *_args) -> None:
        barra = getattr(self._window, "_barra_central", None)
        if self.aba_ativa():
            if barra is not None:
                barra.hide()
                self._barra_oculta_por_navegador = True
            terminal = self._terminal_navegador
            if terminal is not None:
                self.vincular_devtools(
                    getattr(self._painel, "view_atual", lambda: None)()
                )
            return
        if barra is not None and self._barra_oculta_por_navegador:
            self._barra_oculta_por_navegador = False
            if getattr(barra, "modo_atual", None) is not None:
                barra.show()

    def sincronizar_url(self, url: str) -> None:
        """Mantido para compatibilidade; a URL pertence à barra do navegador."""
        if self.aba_ativa() and self._painel is not None:
            atualizar = getattr(self._painel, "_atualizar_barra_endereco", None)
            if callable(atualizar):
                atualizar(url)

    def atualizar_tema(self, tema=None) -> None:
        for painel in (self._painel, self._terminal_navegador):
            atualizar = getattr(painel, "atualizar_tema", None)
            if callable(atualizar):
                atualizar(tema)

    def atualizar_configuracao(self) -> None:
        """Reaplica dimensões da barra quando configurar.json é recarregado."""
        self.atualizar_tema()

    def _agendar_abertura_inicial(
        self, target: str, nova_aba: bool
    ) -> bool:
        """Deixa a barra e a IDE redesenharem antes de carregar o WebEngine."""
        try:
            from PySide6.QtCore import QCoreApplication, QTimer
        except ImportError:
            return False
        if QCoreApplication.instance() is None:
            return False

        self._url_abertura_pendente = (target, nova_aba)
        if not self._abertura_agendada:
            self._abertura_agendada = True
            event(
                "BROWSER_OPEN_SCHEDULED",
                component="NAVEGADOR",
                task="browser-open",
                pipeline_stage="OPEN",
            )
            self.show_status("Abrindo navegador…", 0)
            QTimer.singleShot(40, self._abrir_url_pendente)
        return True

    def _abrir_url_pendente(self) -> None:
        self._abertura_agendada = False
        if self._encerrado:
            self._url_abertura_pendente = None
            return
        pendente = self._url_abertura_pendente
        self._url_abertura_pendente = None
        if pendente is not None:
            self._abrir_url_imediato(*pendente)

    def _abrir_url_imediato(
        self, target: str, nova_aba: bool
    ) -> EditorActionResult:
        painel_existia = self._painel is not None
        event(
            "BROWSER_OPEN_START",
            component="NAVEGADOR",
            task="browser-open",
            pipeline_stage="OPEN",
            reused_panel=painel_existia,
        )
        try:
            painel = self._criar_painel(
                None if painel_existia else target
            )
            abas = getattr(self._window, "tabs", None)
            hospedar = getattr(abas, "abrir_aba_navegador", None)
            if not callable(hospedar):
                event(
                    "BROWSER_OPEN_UNAVAILABLE",
                    component="NAVEGADOR",
                    task="browser-open",
                    pipeline_stage="OPEN",
                    reason="central_tabs_missing",
                )
                return CapabilityUnavailable(
                    "abrir_url",
                    "As abas centrais do editor não estão disponíveis.",
                )
            hospedar(painel)
            self.sincronizar_aba_ativa()
            resultado = (
                painel.abrir_url(target, nova_aba=nova_aba)
                if painel_existia
                else None
            )
            if isinstance(resultado, CapabilityUnavailable):
                event(
                    "BROWSER_OPEN_UNAVAILABLE",
                    component="NAVEGADOR",
                    task="browser-open",
                    pipeline_stage="OPEN",
                    reason="page_navigation_unavailable",
                )
                self.show_status(resultado.message, 5000)
                return resultado

            secao_terminal = getattr(
                self._terminal_navegador, "secao_atual", "devtools"
            )
            terminal_tabs = getattr(self._window, "terminal_tabs", None)
            obter_terminal = getattr(
                terminal_tabs, "obter_aba_navegador", None
            )
            terminal_existente = (
                obter_terminal()
                if callable(obter_terminal)
                else self._terminal_navegador
            )
            terminal = (
                self._abrir_terminal_navegador(
                    secao_terminal if painel_existia else "devtools"
                )
                if not painel_existia or terminal_existente is None
                else self._terminal_navegador
            )
            if terminal is None:
                event(
                    "BROWSER_TOOLS_UNAVAILABLE",
                    component="NAVEGADOR",
                    task="browser-open",
                    pipeline_stage="OPEN",
                    reason="terminal_panel_missing",
                )
                self.show_status(
                    "Navegador aberto; o painel inferior de ferramentas "
                    "não está disponível.",
                    5000,
                )
            else:
                focar = getattr(painel, "focar_pagina_ativa", None)
                if callable(focar):
                    focar()
                status_bar = getattr(self._window, "statusBar", None)
                if callable(status_bar):
                    limpar = getattr(status_bar(), "clearMessage", None)
                    if callable(limpar):
                        limpar()
                event(
                    "BROWSER_TOOLS_READY",
                    component="NAVEGADOR",
                    task="browser-open",
                    pipeline_stage="OPEN",
                )
            event(
                "BROWSER_OPEN_READY",
                component="NAVEGADOR",
                task="browser-open",
                pipeline_stage="OPEN",
            )
            return resultado
        except Exception as exc:
            event(
                "BROWSER_OPEN_FAILED",
                component="NAVEGADOR",
                task="browser-open",
                pipeline_stage="OPEN",
                error_type=type(exc).__name__,
            )
            motivo = f"O navegador não pôde ser aberto: {exc}"
            self.show_status(motivo, 5000)
            return CapabilityUnavailable("abrir_url", motivo)

    def abrir_url(
        self, url: str, nova_aba: bool = False
    ) -> EditorActionResult:
        from _MOTORES_.NAVEGADOR.storage import carregar_buscador_padrao

        target = resolve_browser_address(
            url,
            carregar_buscador_padrao(),
            search_if_invalid=True,
        )
        if target is None:
            event(
                "BROWSER_OPEN_REJECTED",
                component="NAVEGADOR",
                task="browser-open",
                pipeline_stage="OPEN",
                reason="invalid_address",
            )
            return CapabilityUnavailable(
                "abrir_url", "Digite um endereço HTTP(S) válido."
            )
        if not self._motor_ativo():
            event(
                "BROWSER_OPEN_UNAVAILABLE",
                component="NAVEGADOR",
                task="browser-open",
                pipeline_stage="OPEN",
                reason="motor_disabled",
            )
            return CapabilityUnavailable(
                "abrir_url",
                "O motor NAVEGADOR está desativado no perfil ativo.",
            )
        if self._painel is None and self._agendar_abertura_inicial(
            target, nova_aba
        ):
            return None
        return self._abrir_url_imediato(target, nova_aba)

    def obter_contexto_pagina_ativa(self):
        if not self._motor_ativo():
            return CapabilityUnavailable(
                "obter_contexto_pagina_ativa",
                "O motor NAVEGADOR está desativado no perfil ativo.",
            )
        if self._painel is None:
            return CapabilityUnavailable(
                "obter_contexto_pagina_ativa",
                "Nenhuma página web está aberta.",
            )
        try:
            return self._painel.obter_contexto_pagina_ativa()
        except (AttributeError, RuntimeError, TypeError) as exc:
            return CapabilityUnavailable(
                "obter_contexto_pagina_ativa",
                f"Não foi possível obter o contexto da página: {exc}",
            )

    def encerrar(self) -> None:
        self._encerrado = True
        self._url_abertura_pendente = None
        painel = self._painel
        if painel is not None:
            encerrar = getattr(painel, "encerrar", None)
            if callable(encerrar):
                encerrar()
        terminal = self._terminal_navegador
        encerrar_terminal = getattr(terminal, "encerrar", None)
        if callable(encerrar_terminal):
            encerrar_terminal()

