"""Adaptador transitório da API atual da MainWindow para EditorHost.

O adaptador é isolado do pacote ``_NUCLEO_.APP.Main_window`` para poder ser testado
sem importar a janela, PySide6 ou seus módulos de feature. A janela principal
o injeta no TabWidget que cria as abas de editor.
"""
from _NUCLEO_.contratos import (
    CapabilityUnavailable,
    EditorSearchState,
    EditorActionResult,
    EditorUsagesResult,
    MotorIndisponivel,
)


class LegacyMainWindowEditorHost:
    """Traduz atributos/métodos existentes da MainWindow para o contrato."""

    def __init__(self, window: object):
        self._window = window

    def _motor_ativo(self, nome: str) -> bool:
        loader = getattr(self._window, "_motor_loader", None)
        consultar = getattr(loader, "motor_ativo", None)
        if not callable(consultar):
            return True
        try:
            return bool(consultar(nome))
        except (KeyError, ValueError):
            return False

    @staticmethod
    def _indisponivel(capacidade: str, motor: str) -> CapabilityUnavailable:
        return CapabilityUnavailable(
            capacidade,
            f"O motor {motor} está desativado ou indisponível no perfil ativo.",
        )

    @property
    def project_path(self) -> str | None:
        caminho = getattr(self._window, "current_project_path", None)
        return caminho or None

    @property
    def git_available(self) -> bool:
        """Usado pelo gutter para não iniciar Git quando GITS está desligado."""
        return self._motor_ativo("GITS")

    def get_indexer(self):
        if not self._motor_ativo("EDITORES"):
            return self._indisponivel("get_indexer", "EDITORES")
        indexador = getattr(self._window, "_indexador", None)
        if indexador is None:
            return CapabilityUnavailable(
                "get_indexer", "O indexador do projeto não está disponível."
            )
        return indexador

    def open_file(
        self,
        path: str,
        line: int | None = None,
        position: int | None = None,
        highlight: bool = False,
    ) -> EditorActionResult:
        if not self._motor_ativo("EDITORES"):
            return self._indisponivel("open_file", "EDITORES")
        if not path:
            return CapabilityUnavailable("open_file", "O caminho do arquivo está vazio.")

        abrir = getattr(self._window, "abrir_arquivo", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_file", "A janela não oferece abertura de arquivos."
            )
        abrir(path)

        if line is None and position is None:
            return None

        editor = self._editor_para_caminho(path)
        if editor is None:
            return CapabilityUnavailable(
                "open_file", f"Não foi possível abrir {path!r} no editor."
            )
        if line is not None:
            ir_para_linha = getattr(editor, "ir_para_linha", None)
            if not callable(ir_para_linha):
                return CapabilityUnavailable(
                    "open_file", "O editor aberto não permite navegar por linha."
                )
            ir_para_linha(max(1, int(line)))
            if highlight:
                destacar = getattr(editor, "highlight_line", None)
                if callable(destacar):
                    destacar(max(1, int(line)))
        elif position is not None:
            obter_cursor = getattr(editor, "textCursor", None)
            definir_cursor = getattr(editor, "setTextCursor", None)
            if not callable(obter_cursor) or not callable(definir_cursor):
                return CapabilityUnavailable(
                    "open_file", "O editor aberto não permite posicionar o cursor."
                )
            cursor = obter_cursor()
            cursor.setPosition(max(0, int(position)))
            definir_cursor(cursor)
            garantir_visivel = getattr(editor, "ensureCursorVisible", None)
            if callable(garantir_visivel):
                garantir_visivel()
        return None

    def _editor_para_caminho(self, path: str):
        tabs = getattr(self._window, "tabs", None)
        editores = getattr(tabs, "editores", None)
        if not isinstance(editores, dict):
            return None
        import os

        alvo = os.path.normcase(os.path.abspath(path))
        for indice, editor in list(editores.items()):
            caminho = getattr(editor, "file_path", None)
            if caminho and os.path.normcase(os.path.abspath(caminho)) == alvo:
                selecionar = getattr(tabs, "setCurrentIndex", None)
                if callable(selecionar):
                    selecionar(indice)
                return editor
        return None

    def open_search(
        self, mode: str | None = None, text: str = ""
    ) -> EditorActionResult:
        if not self._motor_ativo("BUSCAS") or getattr(
            self._window, "_motor_busca", None
        ) is None:
            return self._indisponivel("open_search", "BUSCAS")

        modo = (mode or "arquivo").lower()
        if modo in ("arquivo", "file", "inline"):
            abrir = getattr(self._window, "abrir_busca", None)
            if callable(abrir):
                abrir(text)
                return None
        elif modo in ("substituicao", "substituição", "replace"):
            abrir = getattr(self._window, "abrir_substituicao", None)
            if callable(abrir):
                abrir()
                return None
        elif modo in ("projeto", "project", "global"):
            abrir = getattr(self._window, "buscar_no_projeto", None)
            if callable(abrir):
                abrir()
                return None

        return CapabilityUnavailable(
            "open_search", f"Modo de busca não disponível: {mode!r}."
        )

    def get_search_state(self):
        barra = self._barra_busca()
        if isinstance(barra, CapabilityUnavailable):
            return barra
        try:
            return EditorSearchState(
                text=barra.texto(),
                case_sensitive=bool(barra.maiuscula),
                regex=bool(barra.regex),
            )
        except (AttributeError, RuntimeError):
            return CapabilityUnavailable(
                "get_search_state", "O estado da busca não está disponível."
            )

    def connect_search_actions(self, actions) -> EditorActionResult:
        return self._conectar_acoes_busca(actions, conectar=True)

    def disconnect_search_actions(self, actions) -> EditorActionResult:
        return self._conectar_acoes_busca(actions, conectar=False)

    def _barra_busca(self):
        if not self._motor_ativo("BUSCAS") or getattr(
            self._window, "_motor_busca", None
        ) is None:
            return self._indisponivel("search_bar", "BUSCAS")
        barra = getattr(self._window, "_barra_central", None)
        if barra is None:
            return CapabilityUnavailable(
                "search_bar", "A barra de busca não está disponível."
            )
        return barra

    def _conectar_acoes_busca(self, actions, *, conectar: bool):
        barra = self._barra_busca()
        if isinstance(barra, CapabilityUnavailable):
            return barra

        sinais = {
            "next": getattr(barra, "proximo", None),
            "previous": getattr(barra, "anterior", None),
            "case_changed": getattr(
                getattr(barra, "_chk_maiuscula", None), "stateChanged", None
            ),
            "regex_changed": getattr(
                getattr(barra, "_chk_regex", None), "stateChanged", None
            ),
            "replace_one": getattr(barra, "substituir_um", None),
            "replace_all": getattr(barra, "substituir_tudo", None),
        }
        operacoes = []
        for nome, callback in actions.items():
            sinal = sinais.get(nome)
            operacao = getattr(sinal, "connect" if conectar else "disconnect", None)
            if not callable(operacao) or not callable(callback):
                return CapabilityUnavailable(
                    "search_actions", f"A ação de busca {nome!r} não está disponível."
                )
            operacoes.append((nome, sinal, callback, operacao))

        concluidas = []
        for nome, sinal, callback, operacao in operacoes:
            try:
                operacao(callback)
            except (RuntimeError, TypeError):
                if conectar:
                    for _, sinal_conectado, slot_conectado, _ in reversed(concluidas):
                        desconectar = getattr(sinal_conectado, "disconnect", None)
                        if callable(desconectar):
                            try:
                                desconectar(slot_conectado)
                            except (RuntimeError, TypeError):
                                pass
                    return CapabilityUnavailable(
                        "search_actions", f"Não foi possível conectar {nome!r}."
                    )
            else:
                concluidas.append((nome, sinal, callback, operacao))
        return None

    def update_search_counter(self, text: str) -> EditorActionResult:
        barra = self._barra_busca()
        if isinstance(barra, CapabilityUnavailable):
            return barra
        atualizar = getattr(barra, "atualizar_contador", None)
        if not callable(atualizar):
            return CapabilityUnavailable(
                "update_search_counter", "A barra não oferece contador de busca."
            )
        atualizar(text)
        return None

    def close_search(self) -> EditorActionResult:
        barra = self._barra_busca()
        if isinstance(barra, CapabilityUnavailable):
            return barra
        barra.hide()
        return None

    def run_current_file(self) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel("run_current_file", "TERMINAIS")
        terminais = getattr(self._window, "terminal_tabs", None)
        if terminais is not None and not getattr(
            terminais, "terminal_disponivel", True
        ):
            return self._indisponivel("run_current_file", "TERMINAIS")
        return self._call("run_current_file", "executar_codigo")

    def run_file(self, path: str) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel("run_file", "TERMINAIS")
        opened = self.open_file(path)
        if isinstance(opened, CapabilityUnavailable):
            return opened
        if self._editor_para_caminho(path) is None:
            return CapabilityUnavailable(
                "run_file", f"Não foi possível abrir {path!r} para execução."
            )
        return self.run_current_file()

    def start_debug(self) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel("start_debug", "TERMINAIS")
        terminais = getattr(self._window, "terminal_tabs", None)
        if terminais is not None and not getattr(
            terminais, "terminal_disponivel", True
        ):
            return self._indisponivel("start_debug", "TERMINAIS")
        return self._call("start_debug", "_iniciar_debug")

    def debug_file(self, path: str) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel("debug_file", "TERMINAIS")
        opened = self.open_file(path)
        if isinstance(opened, CapabilityUnavailable):
            return opened
        if self._editor_para_caminho(path) is None:
            return CapabilityUnavailable(
                "debug_file", f"Não foi possível abrir {path!r} para depuração."
            )
        return self.start_debug()

    def usages_for_file(self, path: str) -> EditorUsagesResult:
        indexador = self.get_indexer()
        if isinstance(indexador, CapabilityUnavailable):
            return indexador
        consultas = getattr(indexador, "consultas", None)
        consultar = getattr(consultas, "usages_por_arquivo", None)
        if not callable(consultar):
            return CapabilityUnavailable(
                "usages_for_file",
                "O indexador de símbolos não está disponível.",
            )
        return consultar(path)

    def get_theme(self):
        tema = getattr(self._window, "_tema", None)
        obter_dados = getattr(tema, "dados", None)
        if not callable(obter_dados):
            return CapabilityUnavailable(
                "get_theme", "O tema da aplicação não está disponível."
            )
        return obter_dados()

    def open_pip_log(self, title: str):
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel("open_pip_log", "TERMINAIS")
        terminais = getattr(self._window, "terminal_tabs", None)
        if terminais is None or not getattr(
            terminais, "terminal_disponivel", True
        ):
            return self._indisponivel("open_pip_log", "TERMINAIS")
        abrir = getattr(terminais, "abrir_aba_pip", None)
        if not callable(abrir):
            return CapabilityUnavailable(
                "open_pip_log", "O painel de terminais não oferece log do pip."
            )
        try:
            return abrir(title)
        except MotorIndisponivel as exc:
            return CapabilityUnavailable("open_pip_log", str(exc))

    def refresh_package_manager(self) -> EditorActionResult:
        if not self._motor_ativo("TERMINAIS"):
            return self._indisponivel(
                "refresh_package_manager", "TERMINAIS"
            )
        if not self._motor_ativo("AMBIENTE_python"):
            return self._indisponivel(
                "refresh_package_manager", "AMBIENTE_python"
            )
        terminais = getattr(self._window, "terminal_tabs", None)
        if terminais is None or not getattr(
            terminais, "terminal_disponivel", True
        ):
            return CapabilityUnavailable(
                "refresh_package_manager", "O painel de pacotes não está disponível."
            )
        loader = getattr(self._window, "_motor_loader", None)
        carregar = getattr(loader, "carregar_modulo", None)
        if not callable(carregar):
            return CapabilityUnavailable(
                "refresh_package_manager", "O carregador de motores não está disponível."
            )
        try:
            classe = carregar(
                "AMBIENTE_python", "gerenciador_pacotes"
            ).GerenciadorPacotes
        except (AttributeError, MotorIndisponivel) as exc:
            return CapabilityUnavailable("refresh_package_manager", str(exc))
        for indice in range(terminais.count()):
            widget = terminais.widget(indice)
            if isinstance(widget, classe):
                widget.atualizar()
                return None
        return None

    def show_status(
        self, message: str, timeout_ms: int = 0
    ) -> EditorActionResult:
        obter_barra = getattr(self._window, "statusBar", None)
        if not callable(obter_barra):
            return CapabilityUnavailable(
                "show_status",
                "A janela não oferece uma barra de status.",
            )

        barra = obter_barra()
        if not message:
            limpar = getattr(barra, "clearMessage", None)
            if callable(limpar):
                limpar()
                return None
        mostrar = getattr(barra, "showMessage", None)
        if not callable(mostrar):
            return CapabilityUnavailable(
                "show_status",
                "A barra de status não oferece showMessage.",
            )

        mostrar(message, timeout_ms)
        return None

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ) -> EditorActionResult:
        anexar = getattr(self._window, "anexar_contexto_chat", None)
        if not callable(anexar):
            return CapabilityUnavailable(
                "anexar_contexto_chat",
                "A janela não oferece anexos para o chat da IA.",
            )
        return anexar(
            tipo,
            titulo,
            caminho=caminho,
            linhas=linhas,
            conteudo=conteudo,
            focar_input=focar_input,
        )

    def _call(
        self, capability: str, legacy_method: str, *args
    ) -> EditorActionResult:
        method = getattr(self._window, legacy_method, None)
        if not callable(method):
            return CapabilityUnavailable(
                capability,
                f"A janela não oferece {legacy_method}().",
            )

        method(*args)
        return None
