"""Publica arquivos e tag usando a autenticação segura já existente na aba Git."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Signal
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from LOG_.log import log
from _NUCLEO_.contratos import CapabilityUnavailable
from _MOTORES_.EXECUTAVEL.release.readme_links import (
    atualizar_readme_release,
    normalizar_nome_executavel,
)

_ARQ = "executavel.processo_release"


class ProcessoReleaseThread(_ThreadSegura):
    linha = Signal(str)
    permissoes_ausentes = Signal(list)
    concluido = Signal(bool, str)

    def __init__(
        self,
        caminho_projeto: str,
        tag: str,
        arquivos: list[str],
        host,
        parent=None,
        release_externo: dict | None = None,
    ):
        super().__init__(parent)
        self._raiz = caminho_projeto
        self._tag = tag
        self._arquivos = list(dict.fromkeys(arquivos))
        self._host = host
        self._release_externo = dict(release_externo or {})

    @staticmethod
    def _repositorio_do_remoto(repo_url: str) -> str:
        partes = urlsplit(str(repo_url or "").strip())
        if not partes.hostname or partes.hostname.casefold() != "github.com":
            raise RuntimeError(
                "O remoto do projeto não é um repositório válido do GitHub."
            )
        caminho = partes.path.strip("/").removesuffix(".git")
        componentes = [parte for parte in caminho.split("/") if parte]
        if len(componentes) != 2:
            raise RuntimeError(
                "Não foi possível identificar owner/repo no remoto GitHub."
            )
        return "/".join(componentes)

    def _atualizar_readme_release(self, repo_url: str) -> None:
        arquivo_config = Path(self._raiz) / ".hen" / "release" / "release.json"
        try:
            config = json.loads(arquivo_config.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Não foi possível ler a configuração do release: {exc}"
            ) from exc
        if not isinstance(config, dict):
            raise RuntimeError("A configuração do release precisa ser um objeto JSON.")

        nome = str(config.get("nome") or "").strip()
        if not nome:
            raise RuntimeError("O nome do executável não está configurado.")
        if self._release_externo.get("habilitado"):
            owner = str(self._release_externo.get("owner") or "").strip()
            repositorio = str(self._release_externo.get("nome") or "").strip()
            destino = f"{owner}/{repositorio}"
        else:
            destino = self._repositorio_do_remoto(repo_url)

        executavel = normalizar_nome_executavel(nome) + ".exe"
        atualizar_readme_release(
            Path(self._raiz) / "README.md",
            destino,
            executavel,
            self._tag,
            nome,
        )
        self._arquivos = list(dict.fromkeys([*self._arquivos, "README.md"]))
        self.linha.emit(
            f"README atualizado com os links do release {self._tag}."
        )

    def parar(self):
        self.requestInterruption()

    def _verificar_cancelamento(self):
        if self.isInterruptionRequested():
            raise RuntimeError("Publicação cancelada.")

    def _resultado(self, resultado, etapa: str):
        if isinstance(resultado, CapabilityUnavailable):
            raise RuntimeError(resultado.message)
        texto = (resultado.saida or resultado.erro or "").strip()
        if texto:
            self.linha.emit(texto)
        if not resultado.ok:
            raise RuntimeError(f"{etapa} falhou: {texto or 'Git retornou erro.'}")

    @staticmethod
    def _texto_resultado(resultado) -> str:
        if isinstance(resultado, CapabilityUnavailable):
            return str(resultado.message)
        return "\n".join(
            texto.strip()
            for texto in (resultado.saida, resultado.erro)
            if texto and texto.strip()
        )

    @classmethod
    def _branch_remota_ausente(cls, resultado) -> bool:
        texto = cls._texto_resultado(resultado).casefold()
        return any(
            trecho in texto
            for trecho in (
                "couldn't find remote ref",
                "could not find remote ref",
                "no such ref was fetched",
                "não foi possível encontrar a referência remota",
            )
        )

    @classmethod
    def _push_rejeitado_por_divergencia(cls, resultado) -> bool:
        texto = cls._texto_resultado(resultado).casefold()
        return any(
            trecho in texto
            for trecho in (
                "non-fast-forward",
                "non fast forward",
                "fetch first",
                "remote contains work that you do not have locally",
                "tip of your current branch is behind",
                "atualizações foram rejeitadas porque o remoto",
                "atualizacao foi rejeitada porque o remoto",
            )
        )

    @classmethod
    def _rebase_ja_encerrado(cls, resultado) -> bool:
        texto = cls._texto_resultado(resultado).casefold()
        return any(
            trecho in texto
            for trecho in (
                "no rebase in progress",
                "no rebase to abort",
                "não há rebase em andamento",
            )
        )

    @classmethod
    def _rebase_falhou_por_conflito(cls, resultado) -> bool:
        texto = cls._texto_resultado(resultado).casefold()
        return any(
            trecho in texto
            for trecho in (
                "conflict",
                "conflicts",
                "conflito",
                "could not apply",
                "resolve all conflicts",
            )
        )

    def _push_branch_resiliente(
        self,
        repo_url: str,
        branch: str,
        tag: str | None = None,
    ) -> bool:
        """Busca a branch e tenta rebase seguro somente após rejeição por divergência."""
        self._verificar_cancelamento()
        self.linha.emit(f"Verificando a branch {branch} no GitHub...")
        fetch = self._host.run_git(
            ["fetch", "origin", branch],
            self._raiz,
            authenticated=True,
        )
        if isinstance(fetch, CapabilityUnavailable):
            self._resultado(fetch, "Fetch da branch")
        if fetch.ok:
            self._resultado(fetch, "Fetch da branch")
        elif self._branch_remota_ausente(fetch):
            self.linha.emit(
                "A branch remota ainda não existe; o primeiro envio poderá criá-la."
            )
        else:
            self._resultado(fetch, "Fetch da branch")

        self._verificar_cancelamento()
        self.linha.emit(f"Enviando branch {branch}...")
        push = self._host.run_git(
            ["push", "-u", repo_url, branch],
            self._raiz,
            authenticated=True,
        )
        if isinstance(push, CapabilityUnavailable):
            self._resultado(push, "Push da branch")
            return False
        if push.ok:
            self._resultado(push, "Push da branch")
            if tag:
                self._verificar_cancelamento()
                follow_tags = self._host.run_git(
                    ["push", "--follow-tags", repo_url, branch],
                    self._raiz,
                    authenticated=True,
                )
                self._resultado(follow_tags, "Push da tag anotada")
            return False
        if not self._push_rejeitado_por_divergencia(push):
            self._resultado(push, "Push da branch")
            return

        texto_push = self._texto_resultado(push)
        if texto_push:
            self.linha.emit(texto_push)
        self.linha.emit(
            "A branch remota divergiu; tentando sincronização com rebase seguro..."
        )
        self._verificar_cancelamento()
        pull = self._host.run_git(
            ["pull", "--rebase", "--autostash", "origin", branch],
            self._raiz,
            authenticated=True,
        )
        if isinstance(pull, CapabilityUnavailable):
            self._resultado(pull, "Rebase seguro da branch")
        if not pull.ok:
            texto_pull = self._texto_resultado(pull) or "Git retornou erro."
            self.linha.emit(texto_pull)
            abort = self._host.run_git(
                ["rebase", "--abort"],
                self._raiz,
            )
            aborto_confirmado = (
                not isinstance(abort, CapabilityUnavailable)
                and (abort.ok or self._rebase_ja_encerrado(abort))
            )
            conflito = self._rebase_falhou_por_conflito(pull)
            if aborto_confirmado:
                encerramento = (
                    "O rebase automático encontrou um conflito e foi abortado "
                    "com segurança."
                    if conflito
                    else "A sincronização automática não terminou; qualquer "
                    "rebase em andamento foi encerrado."
                )
                mensagem = (
                    f"O histórico local da branch {branch} divergiu do GitHub. "
                    f"{encerramento} "
                    "Os arquivos gerados em .hen/release/ e "
                    ".github/workflows/release-executavel.yml foram preservados "
                    "no estado local; nenhum envio forçado foi feito."
                )
            else:
                causa = (
                    "O rebase automático encontrou um conflito"
                    if conflito
                    else "A sincronização automática não foi concluída"
                )
                texto_abort = self._texto_resultado(abort) or (
                    "o Git não confirmou o encerramento do rebase"
                )
                mensagem = (
                    f"O histórico local da branch {branch} divergiu do GitHub. "
                    f"{causa}, mas não foi possível confirmar o aborto automático: "
                    f"{texto_abort}. Confira o estado do Git antes de continuar."
                )
            mensagem += (
                "\n\nUse Git → GitHub → Baixar para sincronizar o projeto e tente "
                "novamente. Só use o envio forçado do painel Git se realmente "
                "quiser substituir o histórico remoto."
            )
            raise RuntimeError(mensagem)

        self._resultado(pull, "Rebase seguro da branch")
        self._verificar_cancelamento()
        if tag:
            self._resultado(
                self._host.run_git(
                    [
                        "tag",
                        "--force",
                        "--annotate",
                        tag,
                        "--message",
                        f"Release {tag}",
                        "HEAD",
                    ],
                    self._raiz,
                ),
                "Atualização local da tag após rebase",
            )
        retry = self._host.run_git(
            ["push", "--follow-tags", "-u", repo_url, branch],
            self._raiz,
            authenticated=True,
        )
        self._resultado(retry, "Push da branch após sincronização")
        return True

    def run(self):
        sucesso = False
        mensagem_final = "A publicação terminou sem retornar um resultado."
        try:
            if self._host is None:
                raise RuntimeError("O host do motor EXECUTAVEL não foi configurado.")
            from _MOTORES_.EXECUTAVEL.config import garantir_config_build_release

            garantir_config_build_release(self._raiz)
            sessao = self._host.github_session_available()
            if isinstance(sessao, CapabilityUnavailable):
                raise RuntimeError(sessao.message)
            if not sessao:
                raise RuntimeError(
                    "Entre no GitHub pela aba Git antes de publicar o release."
                )
            repositorio = self._host.git_has_repository(self._raiz)
            if isinstance(repositorio, CapabilityUnavailable):
                raise RuntimeError(repositorio.message)
            if not repositorio:
                raise RuntimeError("O projeto não possui um repositório Git.")
            from COMPARTILHADO_.versionamento import (
                comparar_versoes,
                obter_versao_atual,
            )

            versao_mais_alta = obter_versao_atual(self._raiz)
            if (
                versao_mais_alta
                and comparar_versoes(versao_mais_alta, self._tag) > 0
            ):
                raise RuntimeError(
                    f"A versão mais alta encontrada é {versao_mais_alta}, "
                    f"mas este release foi preparado como {self._tag}. "
                    "VERSION foi sincronizado; atualize a configuração do "
                    "release e tente novamente."
                )
            repo_url = self._host.github_repository_url(self._raiz)
            if isinstance(repo_url, CapabilityUnavailable):
                raise RuntimeError(repo_url.message)
            repo_url = repo_url.removesuffix(".git").rstrip("/") + ".git"
            scopes = self._host.github_missing_scopes(["repo", "workflow"])
            if isinstance(scopes, CapabilityUnavailable):
                raise RuntimeError(scopes.message)
            if scopes:
                self.permissoes_ausentes.emit(list(scopes))
                raise RuntimeError(
                    "A sessão GitHub não tem as permissões necessárias: "
                    + ", ".join(scopes)
                )

            if self._release_externo.get("habilitado"):
                self._preparar_release_externo(repo_url)

            remoto_tag = self._host.run_git(
                ["ls-remote", "--tags", repo_url, f"refs/tags/{self._tag}"],
                self._raiz,
                authenticated=True,
            )
            self._resultado(remoto_tag, "Consulta da tag remota")
            if remoto_tag.saida.strip():
                raise RuntimeError(
                    f"A tag {self._tag} já existe no GitHub. Ela não será sobrescrita."
                )

            self._atualizar_readme_release(repo_url)

            local_tag = self._host.run_git(
                ["tag", "--list", self._tag], self._raiz
            )
            self._resultado(local_tag, "Consulta da tag local")
            ja_existe_local = bool(local_tag.saida.strip())
            if ja_existe_local:
                tag_commit = self._host.run_git(
                    ["rev-parse", f"{self._tag}^{{commit}}"], self._raiz
                )
                head = self._host.run_git(["rev-parse", "HEAD"], self._raiz)
                self._resultado(tag_commit, "Leitura da tag local")
                self._resultado(head, "Leitura do commit atual")
                arquivos_tag = self._host.run_git(
                    ["ls-tree", "-r", "--name-only", self._tag, "--", *self._arquivos],
                    self._raiz,
                )
                self._resultado(arquivos_tag, "Verificação dos arquivos da tag")
                rastreados = {linha.strip() for linha in arquivos_tag.saida.splitlines() if linha.strip()}
                alteracoes = self._host.run_git(
                    ["diff", "--name-only", self._tag, "--", *self._arquivos],
                    self._raiz,
                )
                self._resultado(alteracoes, "Verificação dos arquivos de release")
                ausentes = set(self._arquivos) - rastreados
                if (tag_commit.saida.strip() != head.saida.strip()
                        or alteracoes.saida.strip() or ausentes):
                    raise RuntimeError(
                        f"A tag local {self._tag} não representa os arquivos atuais. "
                        "Nenhum arquivo foi sobrescrito."
                    )
                self.linha.emit(
                    f"A tag local {self._tag} já aponta para o commit atual; retomando o envio."
                )
            else:
                self._verificar_cancelamento()
                self._resultado(
                    self._host.run_git(
                        ["add", "-f", "--", *self._arquivos], self._raiz
                    ),
                    "Preparação dos arquivos",
                )
                diff = self._host.run_git(
                    ["diff", "--cached", "--name-only", "--", *self._arquivos],
                    self._raiz,
                )
                self._resultado(diff, "Verificação dos arquivos preparados")
                if diff.saida.strip():
                    self._verificar_cancelamento()
                    self._resultado(
                        self._host.run_git(
                            ["commit", "--only", "-m", f"release: {self._tag}",
                             "--", *self._arquivos],
                            self._raiz,
                        ),
                        "Commit dos arquivos de release",
                    )
                self._verificar_cancelamento()
                self._resultado(
                    self._host.run_git(
                        ["tag", "-a", self._tag, "-m", f"Release {self._tag}"],
                        self._raiz,
                    ),
                    "Criação da tag",
                )

            branch = self._host.git_branch(self._raiz)
            if isinstance(branch, CapabilityUnavailable):
                raise RuntimeError(branch.message)
            branch = branch or "main"
            self._push_branch_resiliente(repo_url, branch, self._tag)
            sucesso = True
            mensagem_final = (
                f"Release {self._tag} enviado. O GitHub Actions iniciará o build."
            )
        except Exception as exc:
            mensagem_final = str(exc)
            try:
                log.erro(_ARQ, "run", mensagem_final)
            except Exception:
                pass
        finally:
            try:
                self.concluido.emit(sucesso, mensagem_final)
            except Exception as exc:
                try:
                    log.erro(_ARQ, "run.finally", f"falha ao notificar a UI: {exc}")
                except Exception:
                    pass

    def _preparar_release_externo(self, origem_privada: str) -> None:
        nome = str(self._release_externo.get("nome") or "").strip()
        dono_esperado = str(self._release_externo.get("owner") or "").strip()
        pasta_configurada = str(self._release_externo.get("pasta") or "").strip()
        if not nome or not dono_esperado:
            raise RuntimeError("A configuração do repositório público está incompleta.")

        caminho_privado = [
            parte
            for parte in urlsplit(origem_privada).path.removesuffix(".git").split("/")
            if parte
        ]
        if (
            len(caminho_privado) == 2
            and "/".join(parte.casefold() for parte in caminho_privado)
            == f"{dono_esperado}/{nome}".casefold()
        ):
            raise RuntimeError(
                "O repositório público não pode ser o mesmo remoto do código privado."
            )

        destino_esperado = (
            Path(self._raiz).resolve().parent / f"{nome}-release"
        ).resolve()
        if pasta_configurada and Path(pasta_configurada).resolve() != destino_esperado:
            raise RuntimeError(
                "A pasta local configurada não corresponde à pasta irmã esperada."
            )

        self._verificar_cancelamento()
        self.linha.emit(
            f"Verificando o destino público {dono_esperado}/{nome}..."
        )
        repositorio = self._host.ensure_public_github_repository(nome)
        if isinstance(repositorio, CapabilityUnavailable):
            raise RuntimeError(repositorio.message)
        if repositorio.get("private"):
            raise RuntimeError("O repositório de distribuição precisa ser público.")
        dono_real = str(repositorio.get("owner") or "").strip()
        nome_real = str(repositorio.get("name") or "").strip()
        if (
            dono_real.casefold() != dono_esperado.casefold()
            or nome_real.casefold() != nome.casefold()
        ):
            raise RuntimeError(
                "A conta ativa ou o nome do repositório mudou; "
                "o destino configurado não corresponde à API do GitHub."
            )

        from _MOTORES_.EXECUTAVEL.release.repositorio_externo import (
            preparar_repositorio_release_externo,
        )

        destino = preparar_repositorio_release_externo(
            self._raiz,
            nome,
            dict(repositorio),
            self._host,
        )
        self.linha.emit(f"Repositório público local pronto: {destino}")

        self._verificar_cancelamento()
        self.linha.emit(
            "Configurando RELEASE_EXTERN_TOKEN no repositório privado..."
        )
        secret = self._host.configure_external_release_secret(self._raiz)
        if isinstance(secret, CapabilityUnavailable):
            raise RuntimeError(secret.message)
        if not secret:
            raise RuntimeError("O GitHub não confirmou a gravação do secret.")
        self.linha.emit(
            "Secret RELEASE_EXTERN_TOKEN configurado; o valor não foi exibido."
        )
