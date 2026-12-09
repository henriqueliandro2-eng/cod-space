"""Adaptador da MainWindow para o contrato ExecutableHost."""

from __future__ import annotations

import re
import subprocess
from typing import Mapping, Sequence
from urllib.parse import urlsplit

from _NUCLEO_.APP.host_adapter_utils import MainWindowHostAdapter
from _NUCLEO_.contratos import (
    CapabilityUnavailable,
    EditorActionResult,
    GitCommandResult,
)


class LegacyMainWindowExecutableHost(MainWindowHostAdapter):
    """Compõe serviços do núcleo, TERMINAIS, GITS e VENV_HEN."""

    @property
    def project_path(self) -> str | None:
        return getattr(self._window, "current_project_path", None) or None

    def get_theme(self) -> Mapping[str, object] | CapabilityUnavailable:
        return self._cores_tema()

    def show_status(
        self, message: str, timeout_ms: int = 0, error: bool = False
    ) -> EditorActionResult:
        return self._mostrar_status(message, timeout_ms, error)

    def shared_python_executable(self) -> str | CapabilityUnavailable:
        if not self._motor_ativo("VENV_HEN"):
            return self._capacidade_motor(
                "shared_python_executable", "VENV_HEN"
            )
        try:
            from COMPARTILHADO_.APPDATA import appdata

            if not appdata.venv_compartilhada_existe:
                return CapabilityUnavailable(
                    "shared_python_executable",
                    "A venv compartilhada ainda não foi criada.",
                )
            return str(appdata.python_compartilhado)
        except Exception as exc:
            return CapabilityUnavailable(
                "shared_python_executable",
                f"Não foi possível consultar a venv compartilhada: {exc}",
            )

    def shared_venv_path(self) -> str | CapabilityUnavailable:
        if not self._motor_ativo("VENV_HEN"):
            return self._capacidade_motor("shared_venv_path", "VENV_HEN")
        try:
            from COMPARTILHADO_.APPDATA import appdata

            return str(appdata.venv_compartilhada)
        except Exception as exc:
            return CapabilityUnavailable(
                "shared_venv_path",
                f"Não foi possível consultar a pasta da venv compartilhada: {exc}",
            )

    def start_process(
        self,
        command: Sequence[str],
        cwd: str,
        env: Mapping[str, str] | None = None,
    ):
        if not self._motor_ativo("TERMINAIS"):
            return self._capacidade_motor("start_process", "TERMINAIS")
        if not command or not cwd:
            return CapabilityUnavailable(
                "start_process", "O comando e a pasta de execução são obrigatórios."
            )
        try:
            from COMPARTILHADO_.processos.processo_sem_console import (
                opcoes_processo_sem_console,
            )

            return subprocess.Popen(
                [str(item) for item in command],
                cwd=str(cwd),
                env=dict(env) if env is not None else None,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **opcoes_processo_sem_console(
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT
                ),
            )
        except Exception as exc:
            return CapabilityUnavailable(
                "start_process", f"Não foi possível iniciar o processo: {exc}"
            )

    def git_installed(self) -> bool | CapabilityUnavailable:
        git = self._git_manager()
        if isinstance(git, CapabilityUnavailable):
            return git
        try:
            return bool(git.git_instalado())
        except Exception as exc:
            return CapabilityUnavailable(
                "git_installed", f"Não foi possível verificar o Git: {exc}"
            )

    def git_has_repository(
        self, project_path: str
    ) -> bool | CapabilityUnavailable:
        git = self._git_manager()
        if isinstance(git, CapabilityUnavailable):
            return git
        try:
            return bool(git.tem_git(project_path))
        except Exception as exc:
            return CapabilityUnavailable(
                "git_has_repository",
                f"Não foi possível verificar o repositório Git: {exc}",
            )

    def github_session_available(self) -> bool | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor("github_session_available", "GITS")
        try:
            from _MOTORES_.GITS.git_config import config_github

            return bool(config_github().token)
        except Exception as exc:
            return CapabilityUnavailable(
                "github_session_available",
                f"Não foi possível consultar a sessão GitHub: {exc}",
            )

    def github_account_login(self) -> str | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor("github_account_login", "GITS")
        try:
            from _MOTORES_.GITS.git_config import config_github

            login = config_github().login.strip()
            if not login:
                return CapabilityUnavailable(
                    "github_account_login", "Entre no GitHub pela aba Git primeiro."
                )
            return login
        except Exception as exc:
            return CapabilityUnavailable(
                "github_account_login",
                f"Não foi possível consultar a conta GitHub: {exc}",
            )

    def verify_github_scopes(
        self, required: Sequence[str]
    ) -> bool | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor("verify_github_scopes", "GITS")
        try:
            from _MOTORES_.GITS.git_api import GitHubAPI

            return GitHubAPI().validar_scopes(set(required))
        except Exception as exc:
            return CapabilityUnavailable(
                "verify_github_scopes",
                f"Não foi possível validar as permissões GitHub: {exc}",
            )

    def github_missing_scopes(
        self, required: Sequence[str]
    ) -> list[str] | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor("github_missing_scopes", "GITS")
        try:
            from _MOTORES_.GITS.git_api import GitHubAPI

            return GitHubAPI().escopos_ausentes(set(required))
        except Exception as exc:
            return CapabilityUnavailable(
                "github_missing_scopes",
                f"Não foi possível validar as permissões GitHub: {exc}",
            )

    def open_github_account(self) -> None | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor("open_github_account", "GITS")
        try:
            painel = getattr(self._window, "painel_git", None)
            abrir = getattr(painel, "abrir_conta_token", None)
            if not callable(abrir):
                return CapabilityUnavailable(
                    "open_github_account",
                    "A aba Git → Conta não está disponível nesta janela.",
                )
            return abrir()
        except Exception as exc:
            return CapabilityUnavailable(
                "open_github_account",
                f"Não foi possível abrir a tela Git → Conta: {exc}",
            )

    def ensure_public_github_repository(
        self, name: str
    ) -> Mapping[str, object] | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor(
                "ensure_public_github_repository", "GITS"
            )
        try:
            from _MOTORES_.GITS.git_api import GitHubAPI

            repository = GitHubAPI().garantir_repositorio_publico(name)
            return {
                "name": str(repository.get("name", "")),
                "owner": str((repository.get("owner") or {}).get("login", "")),
                "html_url": str(repository.get("html_url", "")),
                "clone_url": str(repository.get("clone_url", "")),
                "private": bool(repository.get("private", True)),
            }
        except Exception as exc:
            return CapabilityUnavailable(
                "ensure_public_github_repository",
                f"Não foi possível preparar o repositório público: {exc}",
            )

    def configure_external_release_secret(
        self, project_path: str
    ) -> bool | CapabilityUnavailable:
        if not self._motor_ativo("GITS"):
            return self._capacidade_motor(
                "configure_external_release_secret", "GITS"
            )
        origem = self.github_repository_url(project_path)
        if isinstance(origem, CapabilityUnavailable):
            return origem
        partes = urlsplit(origem)
        componentes = [parte for parte in partes.path.split("/") if parte]
        if len(componentes) != 2:
            return CapabilityUnavailable(
                "configure_external_release_secret",
                "O remoto privado precisa estar no formato github.com/owner/repo.",
            )
        try:
            from _MOTORES_.GITS.git_api import GitHubAPI

            return GitHubAPI().configurar_secret_release_externo(
                componentes[0], componentes[1]
            )
        except Exception as exc:
            return CapabilityUnavailable(
                "configure_external_release_secret",
                f"Não foi possível gravar RELEASE_EXTERN_TOKEN: {exc}",
            )

    def github_repository_url(
        self, project_path: str
    ) -> str | CapabilityUnavailable:
        git = self._git_manager()
        if isinstance(git, CapabilityUnavailable):
            return git
        try:
            resultado = git._executar(
                ["config", "--get", "remote.origin.url"], project_path
            )
            if not resultado.ok:
                return CapabilityUnavailable(
                    "github_repository_url",
                    "Não foi possível ler o remoto origin.",
                )
            origem = str(resultado.saida or "").strip()
            origem = re.sub(r"^https://[^/@]+@", "https://", origem)
            partes = urlsplit(origem)
            if partes.hostname and partes.hostname.casefold() == "github.com":
                caminho = partes.path.removesuffix(".git").rstrip("/")
                return f"https://github.com{caminho}"
            ssh = re.fullmatch(r"git@github\.com:(.+?)(?:\.git)?", origem)
            if ssh:
                return f"https://github.com/{ssh.group(1)}"
            return CapabilityUnavailable(
                "github_repository_url",
                "O remoto origin não é um repositório do GitHub.",
            )
        except Exception as exc:
            return CapabilityUnavailable(
                "github_repository_url",
                f"Não foi possível consultar o remoto GitHub: {exc}",
            )

    def git_branch(self, project_path: str) -> str | CapabilityUnavailable:
        git = self._git_manager()
        if isinstance(git, CapabilityUnavailable):
            return git
        try:
            return str(git.branch_atual(project_path) or "")
        except Exception as exc:
            return CapabilityUnavailable(
                "git_branch", f"Não foi possível consultar a branch Git: {exc}"
            )

    def run_git(
        self,
        arguments: Sequence[str],
        project_path: str,
        authenticated: bool = False,
    ) -> GitCommandResult | CapabilityUnavailable:
        git = self._git_manager()
        if isinstance(git, CapabilityUnavailable):
            return git
        try:
            comando = str(arguments[0]).casefold() if arguments else ""
            comandos_remotos = {"clone", "fetch", "ls-remote", "pull", "push"}
            autenticacao_github = authenticated or (
                comando in comandos_remotos
                and git._operacao_usa_github(list(arguments), project_path)
            )
            if autenticacao_github:
                from _MOTORES_.GITS.git_config import config_github

                token = config_github().token
                if not token:
                    return CapabilityUnavailable(
                        "run_authenticated_git",
                        "Nenhuma conta GitHub autenticada ativa.",
                    )
                result = git.executar_autenticado(
                    list(arguments), project_path, token
                )
            else:
                result = git._executar(list(arguments), project_path)
            return GitCommandResult(
                bool(result.ok),
                str(result.saida or ""),
                str(result.erro or ""),
            )
        except Exception as exc:
            return CapabilityUnavailable(
                "run_git", f"Não foi possível executar Git: {exc}"
            )

    def _git_manager(self):
        try:
            from _MOTORES_.GITS.git_gerente import GerenciadorGit

            # EXECUTAVEL pode ser carregado antes da aba Git. O serviço Git é
            # independente da UI e precisa estar disponível para o Release.
            return GerenciadorGit()
        except Exception as exc:
            return CapabilityUnavailable(
                "git", f"Não foi possível carregar o serviço Git: {exc}"
            )
