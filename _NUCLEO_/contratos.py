"""Contratos independentes de Qt usados nas fronteiras entre módulos.

Este arquivo não importa a MainWindow nem widgets. Os adaptadores de cada
composição traduzem as APIs concretas para estes protocolos.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Mapping, Protocol, Sequence, TypeAlias


@dataclass(frozen=True)
class CapabilityUnavailable:
    """Resultado explícito quando um módulo/serviço opcional não está presente."""

    capability: str
    message: str


class MotorEstado(str, Enum):
    """Estados públicos possíveis no ciclo de vida de um motor."""

    DISPONIVEL = "disponivel"
    INICIANDO = "iniciando"
    ATIVO = "ativo"
    DESATIVADO = "desativado"
    AUSENTE = "ausente"
    FALHOU = "falhou"
    BLOQUEADO = "bloqueado"
    ENCERRADO = "encerrado"


class MotorIndisponivel(RuntimeError):
    """Erro-base para estados em que um motor não pode ser usado."""

    estado = MotorEstado.FALHOU

    def __init__(self, motor: str, motivo: str):
        self.motor = motor
        self.motivo = motivo
        super().__init__(f"Motor {motor}: {motivo}")


class MotorDesativado(MotorIndisponivel):
    """O motor foi desligado explicitamente pelo perfil ativo."""

    estado = MotorEstado.DESATIVADO


class MotorAusente(MotorIndisponivel):
    """O pacote principal do motor não está instalado/presente."""

    estado = MotorEstado.AUSENTE


class MotorFalhou(MotorIndisponivel):
    """O motor existe, mas falhou durante importação ou inicialização."""

    estado = MotorEstado.FALHOU

    def __init__(self, motor: str, motivo: str, erro: BaseException):
        self.erro = erro
        super().__init__(motor, motivo)


class MotorDependenciaIndisponivel(MotorIndisponivel):
    """Uma dependência obrigatória foi desligada no perfil."""

    estado = MotorEstado.BLOQUEADO


EditorActionResult: TypeAlias = CapabilityUnavailable | None
EditorUsagesResult: TypeAlias = Mapping[int, int] | CapabilityUnavailable


@dataclass(frozen=True)
class EditorSearchState:
    """Snapshot sem dependência de widget dos controles de busca do editor."""

    text: str
    case_sensitive: bool
    regex: bool


class PipLogHandle(Protocol):
    """Interface mínima para registrar a saída de uma operação pip."""

    def append_log(self, text: str) -> None:
        ...

    def ao_concluir(self, sucesso: bool, msg: str = "") -> None:
        ...


class ProcessHandle(Protocol):
    """Interface mínima de um processo iniciado pelo host."""

    stdout: object

    def wait(self) -> int:
        ...

    def poll(self) -> int | None:
        ...

    def terminate(self) -> None:
        ...


@dataclass(frozen=True)
class GitCommandResult:
    """Resultado de uma operação Git exposto sem importar o motor GITS."""

    ok: bool
    saida: str
    erro: str


class EditorHost(Protocol):
    """Serviços da aplicação que o editor pode solicitar ao host.

    O parent Qt do widget continua responsável apenas pela hierarquia e pelo
    ciclo de vida dos widgets; este protocolo é a fronteira de serviços.
    """

    @property
    def project_path(self) -> str | None:
        """Raiz do projeto atual, ou ``None`` quando não há projeto."""
        ...

    @property
    def git_available(self) -> bool:
        """Indica se o motor GITS pode ser consultado pelo editor."""
        ...

    def get_indexer(self) -> object | CapabilityUnavailable:
        """Obtém o indexador do projeto, se estiver disponível."""
        ...

    def open_file(
        self,
        path: str,
        line: int | None = None,
        position: int | None = None,
        highlight: bool = False,
    ) -> EditorActionResult:
        """Solicita a abertura de um arquivo e, opcionalmente, posiciona o cursor."""
        ...

    def open_search(
        self, mode: str | None = None, text: str = ""
    ) -> EditorActionResult:
        """Solicita uma busca ao núcleo sem expor os widgets da janela."""
        ...

    def get_search_state(self) -> EditorSearchState | CapabilityUnavailable:
        """Lê o estado da barra de busca sem expor o widget."""
        ...

    def connect_search_actions(
        self, actions: Mapping[str, Callable[..., object]]
    ) -> EditorActionResult:
        """Conecta ações de navegação/substituição da busca."""
        ...

    def disconnect_search_actions(
        self, actions: Mapping[str, Callable[..., object]]
    ) -> EditorActionResult:
        """Desconecta as ações anteriormente ligadas à busca."""
        ...

    def update_search_counter(self, text: str) -> EditorActionResult:
        """Atualiza o contador da busca, se a barra estiver disponível."""
        ...

    def close_search(self) -> EditorActionResult:
        """Fecha a barra de busca, se estiver disponível."""
        ...

    def run_current_file(self) -> EditorActionResult:
        """Solicita a execução do arquivo/editor ativo."""
        ...

    def run_file(self, path: str) -> EditorActionResult:
        """Abre e solicita a execução de um arquivo específico."""
        ...

    def start_debug(self) -> EditorActionResult:
        """Solicita uma sessão de depuração para o editor ativo."""
        ...

    def debug_file(self, path: str) -> EditorActionResult:
        """Abre e solicita a depuração de um arquivo específico."""
        ...

    def usages_for_file(self, path: str) -> EditorUsagesResult:
        """Obtém a contagem de usos por linha, se houver um indexador."""
        ...

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        """Obtém os dados do tema atual sem expor o gerenciador da janela."""
        ...

    def open_pip_log(
        self, title: str
    ) -> PipLogHandle | CapabilityUnavailable:
        """Abre uma aba de saída para pip quando TERMINAIS estiver ativo."""
        ...

    def refresh_package_manager(self) -> EditorActionResult:
        """Atualiza o painel de pacotes se os motores necessários estiverem ativos."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0
    ) -> EditorActionResult:
        """Pede ao host para apresentar uma mensagem de status."""
        ...

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ) -> EditorActionResult:
        """Anexa contexto ao chat sem expor o widget de IA ao editor."""
        ...


class FileTreeHost(Protocol):
    """Serviços que a árvore de arquivos recebe do núcleo.

    A árvore permanente do núcleo não deve consultar perfis nem procurar
    widgets irmãos via ``window()``. O host informa capacidades opcionais,
    como Git, e recebe os eventos de arquivo.
    """

    @property
    def git_disponivel(self) -> bool:
        """Indica se o motor Git foi habilitado e carregado."""
        ...

    def arquivo_aberto(self, caminho: str) -> None:
        """Notifica o núcleo de que o usuário abriu um arquivo."""
        ...

    def arquivo_renomeado(self, antigo: str, novo: str) -> None:
        """Notifica o núcleo após a árvore renomear um caminho."""
        ...

    def arquivo_apagado(self, caminho: str) -> None:
        """Notifica o núcleo após mover um caminho para a lixeira."""
        ...

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ) -> EditorActionResult:
        """Anexa um item da árvore ao chat da IA, se disponível."""
        ...


class GitHost(Protocol):
    """Serviços do núcleo que o motor Git pode solicitar.

    O motor Git não deve procurar a MainWindow nem widgets de outros motores.
    A composição da aplicação decide se esses serviços opcionais estão ativos.
    """

    @property
    def project_path(self) -> str | None:
        """Raiz do projeto ativo, ou ``None`` quando não há projeto."""
        ...

    def open_git_panel(self, widget: object) -> EditorActionResult:
        """Pede ao núcleo para abrir o painel Git na área de terminais."""
        ...

    def set_staging_mode(self, active: bool) -> EditorActionResult:
        """Ativa ou encerra o staging quando há projeto e a árvore o suporta."""
        ...


class TerminalHost(Protocol):
    """Serviços do núcleo que o motor TERMINAIS pode solicitar."""

    @property
    def project_path(self) -> str | None:
        """Raiz do projeto atual."""
        ...

    def python_executable(
        self, project_path: str | None = None
    ) -> str | CapabilityUnavailable:
        """Obtém o interpretador da venv do projeto, sem usar o Python da IDE."""
        ...

    def register_installed_packages(
        self, project_path: str, package_specs: list[str]
    ) -> EditorActionResult:
        """Registra pacotes instalados quando AMBIENTE_python está disponível."""
        ...

    def refresh_package_manager(self) -> EditorActionResult:
        """Atualiza o painel de pacotes aberto, se o motor estiver ativo."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        """Solicita ao núcleo que apresente uma mensagem de status."""
        ...


class IntelligenceHost(Protocol):
    """Capacidades opcionais que o motor de IA recebe do núcleo."""

    @property
    def project_path(self) -> str | None:
        ...

    @property
    def active_file_path(self) -> str | None | CapabilityUnavailable:
        ...

    def set_project(self, path: str | None) -> EditorActionResult:
        ...

    def set_active_file(self, path: str | None) -> EditorActionResult:
        ...

    def set_active_file_context(
        self,
        path: str | None,
        lines: tuple[int, int] | None = None,
        content: str | None = None,
    ) -> EditorActionResult:
        """Sincroniza o chip sugerido do arquivo/seleção ativa do editor."""
        ...

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ) -> EditorActionResult:
        """Anexa contexto à próxima mensagem e abre o chat se necessário."""
        ...

    def obter_contexto_pagina_ativa(
        self,
    ) -> Mapping[str, str] | CapabilityUnavailable:
        """Obtém contexto web somente quando a IA solicita explicitamente."""
        ...

    def open_file(self, path: str) -> EditorActionResult:
        ...

    def apply_editor_patch(
        self, path: str, before: str, after: str
    ) -> EditorActionResult:
        """Aplica uma edição no buffer aberto sem expor o widget ao motor."""
        ...

    def open_path(self, path: str) -> EditorActionResult:
        ...

    def refresh_file_tree(self, path: str | None = None) -> EditorActionResult:
        ...

    def refresh_git(self) -> EditorActionResult:
        ...

    def run_project_command(
        self,
        command: str,
        *,
        shell: str,
        label: str,
        on_finished: Callable[[int, str], object],
    ) -> EditorActionResult:
        ...

    def run_git_command(
        self,
        command: str,
        *,
        on_finished: Callable[[int, str], object],
    ) -> EditorActionResult:
        ...

    def package_installed(self, package: str) -> bool | CapabilityUnavailable:
        ...

    def install_project_package(
        self,
        package: str,
        *,
        on_finished: Callable[[int, str], object],
    ) -> EditorActionResult:
        ...

    def open_shared_venv(self, package: str | None = None) -> EditorActionResult:
        ...

    def prepare_shared_runtime(
        self, packages: Sequence[tuple[str, str]]
    ) -> EditorActionResult:
        """Disponibiliza módulos opcionais instalados na venv compartilhada."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        ...

    def obter_contexto_pagina_ativa(
        self,
    ) -> Mapping[str, str] | CapabilityUnavailable:
        """Obtém contexto web somente quando a IA solicita explicitamente."""
        ...


class NavegadorHost(Protocol):
    """Serviços do núcleo expostos ao painel de navegador integrado."""

    def abrir_url(
        self, url: str, nova_aba: bool = False
    ) -> EditorActionResult:
        """Abre um endereço na aba web atual ou cria uma nova."""
        ...

    def obter_contexto_pagina_ativa(
        self,
    ) -> Mapping[str, str] | CapabilityUnavailable:
        """Retorna ``url``, ``titulo`` e ``conteudo_texto`` da página ativa."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0
    ) -> EditorActionResult:
        """Apresenta um aviso discreto na barra de status da IDE."""
        ...


class SACHost(Protocol):
    """Serviços do núcleo que o motor SAC pode solicitar."""

    @property
    def project_path(self) -> str | None:
        ...

    def open_file(self, path: str) -> EditorActionResult:
        """Abre um arquivo por meio do editor, se estiver disponível."""
        ...

    def ao_arquivo_salvo(self, path: str) -> EditorActionResult:
        """Entrega ao SAC a notificação de um arquivo salvo."""
        ...

    def notificar_commit(self) -> EditorActionResult:
        """Entrega ao SAC a notificação opcional de commit."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        ...

    def obter_provedores_ia(
        self, papel: str = "sac"
    ) -> Sequence[Mapping[str, object]] | CapabilityUnavailable:
        """Consulta provedores sem acoplar o SAC ao motor de IA."""
        ...

    def abrir_sac_terminal(self, sac: object) -> EditorActionResult:
        """Solicita a abertura da visão SAC no painel de terminal."""
        ...


class SearchHost(Protocol):
    """Serviços do núcleo que o motor BUSCAS pode solicitar."""

    @property
    def project_path(self) -> str | None:
        """Raiz do projeto atual."""
        ...

    def open_file(
        self, path: str, line: int | None = None, column: int | None = None
    ) -> EditorActionResult:
        """Solicita ao núcleo a abertura de um arquivo ou resultado de busca."""
        ...

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        """Obtém os dados do tema sem expor a janela principal."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0
    ) -> EditorActionResult:
        """Solicita ao núcleo que apresente uma mensagem de status."""
        ...

    def execute_command(self, command: str) -> EditorActionResult:
        """Executa uma ação da paleta sem expor a MainWindow ao motor."""
        ...


class EnvironmentHost(Protocol):
    """Serviços do núcleo que o motor AMBIENTE_python pode solicitar."""

    @property
    def project_path(self) -> str | None:
        ...

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        ...

    def set_selected_python(self, executable: str) -> EditorActionResult:
        ...

    def open_file(self, path: str) -> EditorActionResult:
        ...

    def open_pip_log(self, title: str) -> PipLogHandle | CapabilityUnavailable:
        """Abre um log se TERMINAIS estiver ativo; não é requisito para instalar."""
        ...

    def shared_python_executable(self) -> str | CapabilityUnavailable:
        """Consulta opcional de VENV_HEN; nunca substitui a venv do projeto."""
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        ...


class ExecutableHost(Protocol):
    """Serviços do núcleo e dos motores vizinhos usados pelo motor EXECUTAVEL."""

    @property
    def project_path(self) -> str | None:
        ...

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        ...

    def shared_python_executable(self) -> str | CapabilityUnavailable:
        ...

    def shared_venv_path(self) -> str | CapabilityUnavailable:
        ...

    def start_process(
        self,
        command: Sequence[str],
        cwd: str,
        env: Mapping[str, str] | None = None,
    ) -> ProcessHandle | CapabilityUnavailable:
        """Inicia um processo de build quando TERMINAIS está disponível."""
        ...

    def git_installed(self) -> bool | CapabilityUnavailable:
        ...

    def git_has_repository(self, project_path: str) -> bool | CapabilityUnavailable:
        ...

    def github_session_available(self) -> bool | CapabilityUnavailable:
        ...

    def github_account_login(self) -> str | CapabilityUnavailable:
        """Retorna o login da sessão ativa, sem expor o token."""
        ...

    def verify_github_scopes(
        self, required: Sequence[str]
    ) -> bool | CapabilityUnavailable:
        """Valida permissões OAuth exigidas pela publicação."""
        ...

    def github_missing_scopes(
        self, required: Sequence[str]
    ) -> list[str] | CapabilityUnavailable:
        """Retorna os escopos OAuth ausentes sem expor a credencial."""
        ...

    def open_github_account(self) -> None | CapabilityUnavailable:
        """Abre a aba Git na tela de entrada/troca de token."""
        ...

    def ensure_public_github_repository(
        self, name: str
    ) -> Mapping[str, object] | CapabilityUnavailable:
        """Busca ou cria o destino público sem entregar credenciais ao motor."""
        ...

    def configure_external_release_secret(
        self, project_path: str
    ) -> bool | CapabilityUnavailable:
        """Grava o token GitHub cifrado como secret no repositório de código."""
        ...

    def github_repository_url(
        self, project_path: str
    ) -> str | CapabilityUnavailable:
        """Retorna apenas uma URL pública limpa, nunca uma URL com credenciais."""
        ...

    def git_branch(self, project_path: str) -> str | CapabilityUnavailable:
        ...

    def run_git(
        self,
        arguments: Sequence[str],
        project_path: str,
        authenticated: bool = False,
    ) -> GitCommandResult | CapabilityUnavailable:
        """Executa Git pelo motor GITS sem expor credenciais ao motor EXECUTAVEL."""
        ...


class SharedVenvHost(Protocol):
    """Serviços do núcleo usados pelo motor da venv compartilhada."""

    def venv_path(self) -> str | CapabilityUnavailable:
        ...

    def python_executable(self) -> str | CapabilityUnavailable:
        ...

    def venv_exists(self) -> bool | CapabilityUnavailable:
        ...

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        ...

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        ...
