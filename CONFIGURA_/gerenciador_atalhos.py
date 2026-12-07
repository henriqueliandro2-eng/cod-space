# 📁 CONFIGURA_/gerenciador_atalhos.py
"""
Lê o atalhos.json e registra os QShortcuts na janela principal.
Permite recarregar atalhos em tempo real sem reiniciar a IDE.
Detecta e avisa sobre conflitos entre atalhos (sem bloquear).

✅ AtalhoLivre1–15 mapeados
✅ ctrl-z/y/x/c/v/a removidos de _NATIVOS_QT (eram tratados pelo menu, causando duplo-undo)
   — agora APENAS o Editor.py e a MainWindow controlam esses atalhos
✅ ide::AbrirAutoComplete  → abrir_autocomplete
✅ ide::AbrirEditorConfig  → abrir_configurar
✅ ide::FormatarCodigo     → formatar_codigo_nucleo   (Ctrl+Alt+F)
"""
import json
import os
import shutil
import weakref
from LOG_.log import log
_ARQ = "gerenciador_atalhos.py"
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication
from CONFIGURA_ import (
    ARQUIVO_ATALHOS,
    ARQUIVO_ATALHOS_PADRAO,
    ATALHOS_NAO_REGISTRAR,
    _ler_json,
)
from CONFIGURA_.atalhos_contexto import novo_terminal_deve_estar_habilitado
# Mapa: string do JSON → método da MainWindow
_ACOES: dict[str, str] = {
    # ── Edição básica ──────────────────────────────────────────────
    "editor::Desfazer":                    "desfazer",
    "editor::Refazer":                     "refazer",
    "editor::RefazerAlternativo":          "refazer",
    "editor::SalvarArquivo":               "salvar_arquivo",
    "editor::SelecionarTudo":              "selecionar_tudo",
    "editor::Recortar":                    "recortar",
    "editor::Copiar":                      "copiar",
    "editor::Colar":                       "colar",
    "editor::NovoArquivo":                 "novo_arquivo_aba",
    "editor::AbrirArquivo":                "abrir_arquivo",
    # ── Navegação ──────────────────────────────────────────────────
    "editor::IrParaLinha":                 "ir_para_linha_dialogo",
    "editor::IrParaInicio":                "ir_para_inicio",
    "editor::IrParaFim":                   "ir_para_fim",
    "editor::IrParaDefinicao":             "ir_para_definicao",
    "editor::IrParaDefinicaoMouse":        "ir_para_definicao",
    "editor::VoltarDefinicao":             "voltar_definicao",
    # ── Manipulação de linhas ──────────────────────────────────────
    "editor::MoverLinhaParaCima":          "mover_linha_cima",
    "editor::MoverLinhaParaBaixo":         "mover_linha_baixo",
    "editor::NovaLinhaAbaixo":             "nova_linha_abaixo",
    "editor::ComentarLinha":               "comentar_linha",
    "editor::DeletarLinha":                "deletar_linha",
    "editor::DuplicarLinha":               "duplicar_linha",
    "editor::CentralizarLinha":            "centralizar_linha_cursor",
    # ── Busca ──────────────────────────────────────────────────────
    "busca::AbrirBarra":                   "abrir_busca",
    "busca::BuscarNoArquivo":              "abrir_busca",
    "busca::AbrirSubstituicao":            "abrir_substituicao",
    "busca::IrParaLinha":                  "focar_barra_linha",
    "busca::BuscarMarcacao":               "focar_barra_marcacao",
    "busca::BuscarNoProjeto":              "buscar_no_projeto",
    "busca::AbrirArquivoPorNome":          "focar_barra_arquivo_nome",
    "busca::AbrirCommandPalette":          "abrir_command_palette",
    "busca::SelecionarTodasOcorrencias":   "selecionar_todas_ocorrencias",
    # ── Fonte ──────────────────────────────────────────────────────
    "editor::AumentarFonte":               "aumentar_fonte",
    "editor::DiminuirFonte":               "diminuir_fonte",
    "editor::ResetarFonte":                "resetar_fonte",
    # ── Execução ───────────────────────────────────────────────────
    "editor::ExecutarCodigo":              "executar_codigo",
    # ── Múltiplos cursores ─────────────────────────────────────────
    "editor::AdicionarCursorAcima":        "adicionar_cursor_acima",
    "editor::AdicionarCursorAbaixo":       "adicionar_cursor_abaixo",
    "editor::SelecionarTodasOcorrencias":  "selecionar_todas_ocorrencias",
    "editor::SelecionarProximaOcorrencia": "selecionar_proxima_ocorrencia",
    # ── Dobramento ─────────────────────────────────────────────────
    "editor::RecolherBloco":               "recolher_bloco",
    "editor::ExpandirBloco":               "expandir_bloco",
    "editor::RecolherTudo":                "recolher_tudo",
    "editor::ExpandirTudo":                "expandir_tudo",
    # ── IDE ────────────────────────────────────────────────────────
    "ide::NovoProjeto":                    "abrir_janela_inicial",
    "ide::AbrirProjeto":                   "abrir_projeto",
    "ide::TelaCheia":                      "alternar_tela_cheia",
    "ide::AbrirTarefasGlobais":           "abrir_tarefas",
    "ide::AbrirArquivoAtalhos":            "abrir_arquivo_atalhos",
    "ide::AbrirArquivoConfiguracoes":      "abrir_arquivo_configuracoes",
    "ide::AbrirTarefasDoProjeto":          "abrir_tarefas_projeto",
    "ide::AbrirAutoComplete":              "abrir_autocomplete",
    "ide::AbrirEditorConfig":              "abrir_configurar",
    "ide::AbrirPainelErros":               "abrir_painel_erros",
    "ide::AbrirArquivoNucleo":             "abrir_nucleo_config",
    "ide::AbrirPromptNucleo":              "abrir_prompt_nucleo",   # IMP-D
    "ide::AbrirExecutores":                "abrir_executores",
    "ide::AbrirArquivoExecutavel":         "abrir_executavel_config",
    "ide::FormatarCodigo":                 "formatar_codigo_nucleo",
    "ide::AbrirNavegador":                 "abrir_navegador",
    "navegador::AbrirNavegador":           "abrir_navegador",
    "outline::AlternarFoco":               "alternar_outline",
    # ── Terminal ───────────────────────────────────────────────────
    "terminal::AlternarVisibilidade":      "alternar_terminal",
    "terminal::NovoTerminal":              "novo_terminal",
    "terminal::FecharTerminalAtivo":       "fechar_terminal_ativo",
    "terminal::LimparTerminal":            "limpar_terminal_ativo",
    # ── Painéis visuais ────────────────────────────────────────────
    "ide::AlternarPainelArquivos":         "alternar_painel_arquivos",
    "ide::AlternarPainelIA":               "alternar_painel_ia",
    "ide::AlternarPainelGit":              "alternar_painel_git",
    "ide::AlternarOutline":               "alternar_outline",
    "ide::AlternarEditor":                "alternar_editor",
    # ── Tarefas ────────────────────────────────────────────────────
    "tarefa::CriarVenv":                   "tarefa_criar_venv",
    "tarefa::AtivarVenvAtualizarPip":      "tarefa_ativar_venv",
    "tarefa::ConfigurarNovoProjeto":       "abrir_janela_inicial",
}


def _mapear_teclas_por_acao(dados, registrar) -> dict[str, list[str]]:
    """Monta o cache usando somente teclas que o registrador aceitou."""
    teclas_por_acao: dict[str, list[str]] = {}
    for bloco in dados:
        if not isinstance(bloco, dict):
            continue
        contexto = bloco.get("contexto", "")
        atalhos = bloco.get("atalhos", {})
        if not isinstance(atalhos, dict):
            continue
        for tecla, acao in atalhos.items():
            tecla_formatada = registrar(str(tecla), acao, contexto)
            if tecla_formatada and isinstance(acao, str):
                lista = teclas_por_acao.setdefault(acao, [])
                if tecla_formatada not in lista:
                    lista.append(tecla_formatada)
    return teclas_por_acao


_NATIVOS_QT = {}

class GerenciadorAtalhos(QObject):
    """
    Registra e gerencia todos os QShortcuts da IDE a partir do atalhos.json.

    Uso em MainWindow.__init__:
        self._atalhos = GerenciadorAtalhos(self)
        self._atalhos.carregar()

    Hot-reload: edite e salve o atalhos.json dentro da própria IDE —
    os atalhos são reaplicados automaticamente sem reiniciar.
    """

    atalhos_recarregados = Signal()
    _instancia_ref = None

    def __init__(self, janela):
        super().__init__(janela)
        self._janela    = janela
        self._shortcuts: list[QShortcut] = []
        self._shortcuts_contextuais: dict[QShortcut, str] = {}
        self._teclas_por_acao: dict[str, list[str]] = {}
        type(self)._instancia_ref = weakref.ref(self)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._ao_arquivo_alterado)
        self._app = QApplication.instance()
        if self._app is not None:
            self._app.focusChanged.connect(self._atualizar_contextos)
        for widget in (
            getattr(janela, "tabs", None),
            getattr(janela, "terminal_tabs", None),
        ):
            sinal = getattr(widget, "currentChanged", None)
            if sinal is not None:
                sinal.connect(self._atualizar_contextos)
        self._erro_json: str = ""  # mensagem do último erro de JSON
        self._conectar_tooltips_existentes()

    @classmethod
    def instancia_atual(cls):
        """Retorna a instância viva mais recente, sem mantê-la em memória."""
        referencia = cls._instancia_ref
        return referencia() if referencia is not None else None

    def tecla_da_acao(self, acao: str, fallback: str = "—") -> str:
        """Retorna a primeira tecla ativa da ação ou `fallback`."""
        teclas = self._teclas_por_acao.get(acao, ())
        return teclas[0] if teclas else fallback

    def teclas_da_acao(self, acao: str) -> list[str]:
        """Retorna uma cópia das teclas ativas associadas à ação."""
        return list(self._teclas_por_acao.get(acao, ()))

    def _conectar_tooltips_existentes(self) -> None:
        """Conecta botões criados antes do gerenciador durante a montagem da UI."""
        try:
            for widget in self._janela.findChildren(QObject):
                atualizador = getattr(
                    widget, "_atualizador_tooltip_ajuda", None
                )
                conectar = getattr(
                    atualizador, "conectar_gerenciador", None
                )
                if callable(conectar):
                    conectar(self)
        except RuntimeError:
            # A janela pode estar sendo destruída durante o encerramento.
            return

    def _ao_arquivo_alterado(self, caminho: str):
        if self.carregar(caminho):
            self._janela.statusBar().showMessage(
                "Atalhos recarregados.", 3000
            )
        else:
            self._janela.statusBar().showMessage(
                "Não foi possível recarregar os atalhos; consulte o log.", 5000
            )

    def carregar(self, caminho: str = None) -> bool:
        """
        Carrega o arquivo ativo, o backup ou a configuração de fábrica.
        Garante que o arquivo monitorado exista antes de registrar o watcher.
        """
        caminho = os.path.abspath(caminho or ARQUIVO_ATALHOS)
        caminho_bak = caminho + ".bak"
        try:
            os.makedirs(os.path.dirname(caminho), exist_ok=True)
        except OSError as exc:
            log.erro(_ARQ, "carregar", "não foi possível preparar AppData", str(exc))
            return False

        dados = self._ler_arquivo(caminho, "arquivo ativo")
        fonte_valida = caminho
        if dados is None:
            dados = self._ler_arquivo(caminho_bak, "backup")
            fonte_valida = caminho_bak
            if dados is not None:
                log.aviso(_ARQ, "carregar", f"recuperando atalhos de {caminho_bak}")

        if dados is None:
            dados = self._ler_arquivo(ARQUIVO_ATALHOS_PADRAO, "configuração de fábrica")
            fonte_valida = ARQUIVO_ATALHOS_PADRAO
            if dados is not None:
                log.aviso(
                    _ARQ,
                    "carregar",
                    "arquivo ativo e backup inválidos/ausentes; usando CONFIGURA_/atalhos.json",
                )

        if dados is None:
            self._erro_json = "nenhuma fonte válida de atalhos"
            log.erro(
                _ARQ,
                "carregar",
                "atalhos não carregados: arquivo ativo, backup e configuração de fábrica indisponíveis",
            )
            for sc in self._shortcuts:
                sc.setEnabled(False)
                sc.deleteLater()
            self._shortcuts.clear()
            self._shortcuts_contextuais.clear()
            self._teclas_por_acao = {}
            self.atalhos_recarregados.emit()
            return False

        if fonte_valida != caminho:
            if not self._restaurar_arquivo(fonte_valida, caminho):
                log.erro(
                    _ARQ,
                    "carregar",
                    f"atalhos carregados de {fonte_valida}, mas não foi possível restaurar {caminho}",
                )
        else:
            self._erro_json = ""
            self._salvar_backup(caminho, caminho_bak)

        for sc in self._shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts = []
        self._shortcuts_contextuais.clear()

        # Verifica conflitos
        mapa_teclas: dict[str, list[str]] = {}
        for indice, bloco in enumerate(dados):
            if not isinstance(bloco, dict):
                log.erro(_ARQ, "carregar", f"bloco {indice + 1} não é um objeto JSON")
                continue
            atalhos = bloco.get("atalhos", {})
            if not isinstance(atalhos, dict):
                log.erro(
                    _ARQ, "carregar",
                    f"bloco {indice + 1} tem campo 'atalhos' inválido",
                )
                continue
            contexto = bloco.get("contexto", "?")
            for tecla, acao in atalhos.items():
                chave = self._converter_tecla(str(tecla)).casefold()
                mapa_teclas.setdefault(chave, []).append(f"{contexto}::{acao}")

        conflitos = {k: v for k, v in mapa_teclas.items() if len(v) > 1}
        if conflitos:
            log.aviso(_ARQ, "carregar", f"Conflitos detectados: {list(conflitos.keys())}")

        # Troca o cache de uma vez, somente depois de processar os dados.
        self._teclas_por_acao = _mapear_teclas_por_acao(dados, self._registrar)

        if os.path.isfile(caminho) and caminho not in self._watcher.files():
            if not self._watcher.addPath(caminho):
                log.erro(_ARQ, "carregar", f"QFileSystemWatcher não aceitou {caminho}")
        elif not os.path.isfile(caminho):
            log.erro(
                _ARQ,
                "carregar",
                f"arquivo ativo não foi criado; hot-reload indisponível: {caminho}",
            )

        self._atualizar_contextos()
        self.atalhos_recarregados.emit()
        log.ok(_ARQ, "carregar", f"{len(self._shortcuts)} atalho(s) carregado(s)")
        return True

    def _ler_arquivo(self, caminho: str, descricao: str):
        if not os.path.isfile(caminho):
            log.aviso(_ARQ, "carregar", f"{descricao} ausente: {caminho}")
            return None
        try:
            dados = _ler_json(caminho)
            if not isinstance(dados, list):
                raise ValueError("a raiz do arquivo precisa ser uma lista")
            return dados
        except Exception as exc:
            self._erro_json = str(exc)
            log.erro(_ARQ, "carregar", f"{descricao} inválido: {caminho}", str(exc))
            return None

    def _restaurar_arquivo(self, origem: str, destino: str) -> bool:
        try:
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            if os.path.isfile(destino):
                preservado = destino + ".invalido"
                sufixo = 1
                while os.path.exists(preservado):
                    preservado = f"{destino}.invalido.{sufixo}"
                    sufixo += 1
                shutil.copy2(destino, preservado)
                log.aviso(
                    _ARQ,
                    "_restaurar_arquivo",
                    f"arquivo inválido preservado em {preservado}",
                )
            shutil.copy2(origem, destino)
            return True
        except OSError as exc:
            log.erro(_ARQ, "_restaurar_arquivo", f"não foi possível copiar {origem}", str(exc))
            return False

    def _salvar_backup(self, origem: str, destino: str) -> None:
        try:
            shutil.copy2(origem, destino)
        except Exception as e:
            log.aviso(_ARQ, "_salvar_backup", str(e))

    def recarregar(self):
        self.carregar()

    def _registrar(
        self, tecla: str, acao: str, contexto: str = "Global"
    ) -> str | None:
        if not isinstance(acao, str):
            log.erro(_ARQ, "_registrar", f"Ação inválida para '{tecla}': {acao!r}")
            return None

        sequencia = QKeySequence(self._converter_tecla(tecla))
        if sequencia.isEmpty():
            log.erro(
                _ARQ,
                "_registrar",
                f"Sequência inválida '{tecla}' (ação {acao})",
            )
            return None

        contexto_norm = str(contexto).strip().casefold()
        contextos_foco = {"editor", "terminal"}
        contextos_app = {"global", "workspace", "buscas", "navegador"}
        if contexto_norm not in contextos_foco | contextos_app:
            log.erro(
                _ARQ,
                "_registrar",
                f"Contexto desconhecido '{contexto}' para '{tecla}'",
            )
            return None

        if tecla.lower() in _NATIVOS_QT:
            return None

        if tecla.lower() in ATALHOS_NAO_REGISTRAR:
            log.aviso(
                _ARQ,
                "_registrar",
                f"atalho reservado ao widget nativo e não registrado globalmente: {tecla}",
            )
            return None

        metodo_nome = _ACOES.get(acao)
        if not metodo_nome:
            log.erro(_ARQ, "_registrar", f"Ação '{acao}' não existe em _ACOES")
            return None

        metodo = getattr(self._janela, metodo_nome, None)
        if not callable(metodo):
            log.erro(
                _ARQ,
                "_registrar",
                f"Método '{metodo_nome}' de '{acao}' não existe na MainWindow",
            )
            return None

        try:
            sc = QShortcut(sequencia, self._janela)
            if acao == "terminal::NovoTerminal":
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                self._shortcuts_contextuais[sc] = "terminal_novo"
            elif contexto_norm in contextos_foco:
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                self._shortcuts_contextuais[sc] = contexto_norm
            else:
                sc.setContext(Qt.ApplicationShortcut)
            sc.activated.connect(metodo)
            self._shortcuts.append(sc)
            return sequencia.toString()
        except Exception as e:
            log.erro(_ARQ, "_registrar", f"Erro ao registrar '{tecla}'", str(e))
            return None

    @staticmethod
    def _widget_descendente_de(widget, raiz) -> bool:
        atual = widget
        while atual is not None:
            if atual is raiz:
                return True
            parent = getattr(atual, "parentWidget", None)
            atual = parent() if callable(parent) else None
        return False

    def _foco_esta_no_grupo(self, grupo: str, foco, shortcut=None) -> bool:
        if grupo == "terminal_novo":
            try:
                sequencia = shortcut.key().toString() if shortcut is not None else ""
            except RuntimeError:
                return False
            return novo_terminal_deve_estar_habilitado(sequencia, foco)
        if foco is None:
            return False
        if grupo == "editor":
            obter_focado = getattr(self._janela, "_editor_focado", None)
            alvo = obter_focado() if callable(obter_focado) else None
            tabs = getattr(self._janela, "tabs", None)
            obter_editor = getattr(tabs, "get_current_editor", None)
            if alvo is None:
                alvo = obter_editor() if callable(obter_editor) else None
            return self._widget_descendente_de(foco, alvo)
        if grupo == "terminal":
            tabs = getattr(self._janela, "terminal_tabs", None)
            obter_aba = getattr(tabs, "currentWidget", None)
            alvo = obter_aba() if callable(obter_aba) else None
            return self._widget_descendente_de(foco, alvo)
        return True

    def _atualizar_contextos(self, *_args) -> None:
        foco = self._app.focusWidget() if self._app is not None else None
        for shortcut, grupo in tuple(self._shortcuts_contextuais.items()):
            try:
                shortcut.setEnabled(
                    self._foco_esta_no_grupo(grupo, foco, shortcut)
                )
            except RuntimeError:
                self._shortcuts_contextuais.pop(shortcut, None)

    @staticmethod
    def _converter_tecla(tecla: str) -> str:
        mapa = {
            "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift",
            "meta": "Meta", "win": "Meta",
            "up": "Up", "down": "Down", "left": "Left", "right": "Right",
            "enter": "Return", "return": "Return", "esc": "Escape",
            "tab": "Tab", "del": "Delete", "backspace": "Backspace",
            "space": "Space", "home": "Home", "end": "End",
            "pageup": "PageUp", "pagedown": "PageDown",
            "+": "Plus", "-": "Minus", "=": "Equal",
            "f1":  "F1",  "f2":  "F2",  "f3":  "F3",  "f4":  "F4",
            "f5":  "F5",  "f6":  "F6",  "f7":  "F7",  "f8":  "F8",
            "f9":  "F9",  "f10": "F10", "f11": "F11", "f12": "F12",
        }
        partes = [p for p in tecla.split("-") if p]
        if tecla.endswith("-"):
            partes.append("-")

        return "+".join(

            mapa.get(p.strip().lower(), p.strip().upper())
            for p in partes
        )

    def abrir_para_edicao(self):
        tabs = getattr(self._janela, "tabs", None)
        if tabs:
            tabs.add_new_tab(ARQUIVO_ATALHOS)
