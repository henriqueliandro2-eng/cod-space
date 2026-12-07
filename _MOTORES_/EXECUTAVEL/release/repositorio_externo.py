"""Preparação isolada da pasta irmã para distribuição pública de releases."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from _NUCLEO_.contratos import CapabilityUnavailable


_NOME_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")
_NOME_OWNER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")


def _validar_resultado(resultado, etapa: str) -> str:
    if isinstance(resultado, CapabilityUnavailable):
        raise RuntimeError(resultado.message)
    texto = str(resultado.saida or resultado.erro or "").strip()
    if not resultado.ok:
        raise RuntimeError(f"{etapa} falhou: {texto or 'Git retornou erro.'}")
    return str(resultado.saida or "")


def _normalizar_remoto(url: str) -> str:
    texto = str(url or "").strip()
    ssh = re.fullmatch(r"git@github\.com:(.+?)(?:\.git)?", texto, re.IGNORECASE)
    if ssh:
        caminho = ssh.group(1)
    else:
        partes = urlsplit(texto)
        if partes.hostname is None or partes.hostname.casefold() != "github.com":
            return ""
        caminho = partes.path.strip("/").removesuffix(".git")
    componentes = [parte for parte in caminho.split("/") if parte]
    if len(componentes) != 2:
        return ""
    return "/".join(componente.casefold() for componente in componentes)


def preparar_repositorio_release_externo(
    caminho_projeto: str,
    nome_repo: str,
    repositorio: dict,
    host,
) -> str:
    """Cria ou sincroniza a pasta irmã sem copiar o código do projeto privado.

    O único arquivo que esta rotina adiciona ao repositório público é o README.
    Ela nunca força push nem substitui um README já existente.
    """
    nome_repo = str(nome_repo or "").strip()
    if (
        not _NOME_REPO.fullmatch(nome_repo)
        or nome_repo in {".", ".."}
        or nome_repo.endswith(".")
    ):
        raise ValueError("Nome de repositório público inválido.")

    owner = str(repositorio.get("owner") or "").strip()
    nome_api = str(repositorio.get("name") or "").strip()
    clone_url = str(repositorio.get("clone_url") or "").strip()
    partes_clone = urlsplit(clone_url)
    if (
        not _NOME_OWNER.fullmatch(owner)
        or nome_api.casefold() != nome_repo.casefold()
        or partes_clone.scheme != "https"
        or partes_clone.hostname != "github.com"
        or partes_clone.username is not None
        or partes_clone.password is not None
        or not partes_clone.path.strip("/")
    ):
        raise ValueError("Metadados do repositório público estão incompletos ou inválidos.")

    raiz = Path(caminho_projeto).resolve()
    if not raiz.is_dir():
        raise ValueError("A raiz do projeto privado não existe.")
    destino = raiz.parent / f"{nome_repo}-release"
    if destino.is_symlink():
        raise RuntimeError("A pasta de release não pode ser um link simbólico.")
    destino_resolvido = destino.resolve()
    if raiz == destino_resolvido or raiz in destino_resolvido.parents:
        raise RuntimeError("A pasta de release precisa ficar fora do projeto privado.")
    if destino.exists() and not destino.is_dir():
        raise RuntimeError(f"O destino local já existe e não é uma pasta: {destino}")
    destino.mkdir(parents=True, exist_ok=True)

    possui_git = host.git_has_repository(str(destino))
    if isinstance(possui_git, CapabilityUnavailable):
        raise RuntimeError(possui_git.message)

    if not possui_git:
        conteudo_existente = list(destino.iterdir())
        refs_remotas = _validar_resultado(
            host.run_git(
                ["ls-remote", "--heads", clone_url],
                str(raiz),
                authenticated=True,
            ),
            "Consulta do repositório de distribuição",
        )
        if refs_remotas.strip():
            if conteudo_existente:
                raise RuntimeError(
                    f"A pasta {destino} contém arquivos e o repositório público "
                    "já tem histórico. Clone o repositório nessa pasta antes de "
                    "continuar; nenhum arquivo local foi substituído."
                )
            _validar_resultado(
                host.run_git(
                    ["clone", clone_url, str(destino)],
                    str(raiz),
                    authenticated=True,
                ),
                "Clone do repositório público",
            )
            possui_git = True

    if not possui_git:
        inicializacao = host.run_git(["init", "-b", "main"], str(destino))
        if isinstance(inicializacao, CapabilityUnavailable):
            raise RuntimeError(inicializacao.message)
        if not inicializacao.ok:
            _validar_resultado(
                host.run_git(["init"], str(destino)),
                "Inicialização do repositório público local",
            )
            _validar_resultado(
                host.run_git(["branch", "-M", "main"], str(destino)),
                "Criação da branch inicial",
            )

    origem = host.run_git(["remote", "get-url", "origin"], str(destino))
    if isinstance(origem, CapabilityUnavailable):
        raise RuntimeError(origem.message)
    remoto_atual = str(origem.saida or "").strip() if origem.ok else ""
    if remoto_atual:
        if _normalizar_remoto(remoto_atual) != f"{owner}/{nome_repo}".casefold():
            raise RuntimeError(
                "A pasta local já aponta para outro origin; a IDE não vai "
                "substituir esse remoto."
            )
    else:
        _validar_resultado(
            host.run_git(
                ["remote", "add", "origin", clone_url],
                str(destino),
            ),
            "Configuração do remoto público",
        )

    readme = destino / "README.md"
    readme_rastreado = host.run_git(
        ["ls-files", "--error-unmatch", "README.md"], str(destino)
    )
    if isinstance(readme_rastreado, CapabilityUnavailable):
        raise RuntimeError(readme_rastreado.message)
    if not readme.exists() and not readme_rastreado.ok:
        readme_origem = raiz / "README.md"
        if readme_origem.is_file():
            shutil.copy2(readme_origem, readme)
        else:
            readme.write_text(
                f"# {nome_repo}\n\n"
                "Releases públicos e notas de versão do aplicativo.\n",
                encoding="utf-8",
            )

    estado_readme = host.run_git(
        ["status", "--porcelain", "--", "README.md"], str(destino)
    )
    texto_estado = _validar_resultado(estado_readme, "Verificação do README")
    if texto_estado.strip() and not readme_rastreado.ok:
        _validar_resultado(
            host.run_git(["add", "--", "README.md"], str(destino)),
            "Preparação do README",
        )
        _validar_resultado(
            host.run_git(
                [
                    "config",
                    "user.name",
                    owner,
                ],
                str(destino),
            ),
            "Configuração do autor Git",
        )
        _validar_resultado(
            host.run_git(
                [
                    "config",
                    "user.email",
                    f"{owner}@users.noreply.github.com",
                ],
                str(destino),
            ),
            "Configuração do e-mail Git",
        )
        _validar_resultado(
            host.run_git(
                [
                    "commit",
                    "--only",
                    "-m",
                    "Initialize public release repository",
                    "--",
                    "README.md",
                ],
                str(destino),
            ),
            "Commit inicial do README",
        )
        branch_result = host.run_git(
            ["branch", "--show-current"], str(destino)
        )
        branch = _validar_resultado(branch_result, "Leitura da branch").strip()
        if not branch:
            branch = "main"
            _validar_resultado(
                host.run_git(["branch", "-M", branch], str(destino)),
                "Renomeação da branch inicial",
            )
        _validar_resultado(
            host.run_git(
                ["push", "-u", "origin", branch],
                str(destino),
                authenticated=True,
            ),
            "Envio do README ao repositório público",
        )

    return str(destino_resolvido)
