"""Gera e atualiza, sem duplicação, os links de download do README."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from urllib.parse import quote

MARCADOR_INICIO = "<!-- HEN-RELEASE-LINKS:START -->"
MARCADOR_FIM = "<!-- HEN-RELEASE-LINKS:END -->"

_OWNER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")
_REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")
_TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")
_NOME_INVALIDO = set('<>:"/\\|?*')

CODIGO_ATUALIZADOR_RELEASE = r'''"""Atualiza os links de release delimitados no README."""
import argparse
import re
from pathlib import Path
from urllib.parse import quote

MARCADOR_INICIO = "<!-- HEN-RELEASE-LINKS:START -->"
MARCADOR_FIM = "<!-- HEN-RELEASE-LINKS:END -->"
_OWNER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")
_REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")
_TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")
_NOME_INVALIDO = set('<>:"/\\|?*')


def _validar_repositorio(repositorio):
    partes = str(repositorio or "").strip().split("/")
    if (
        len(partes) != 2
        or not _OWNER_RE.fullmatch(partes[0])
        or not _REPO_RE.fullmatch(partes[1])
        or partes[1].endswith(".")
    ):
        raise ValueError("O destino precisa estar no formato owner/repo válido.")
    return partes[0], partes[1]


def _normalizar_nome_executavel(nome):
    valor = str(nome or "").strip()
    if (
        not valor
        or valor in {".", ".."}
        or any(caractere in valor for caractere in _NOME_INVALIDO)
        or any(ord(caractere) < 32 for caractere in valor)
    ):
        raise ValueError("O nome do executável contém caracteres inválidos.")
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", valor).strip(".-") or "app"


def _gerar_secao_links(repositorio, executavel, tag, newline="\n"):
    owner, nome_repo = _validar_repositorio(repositorio)
    tag = str(tag or "").strip()
    if not _TAG_RE.fullmatch(tag):
        raise ValueError("A tag da versão contém caracteres inválidos.")
    executavel = _normalizar_nome_executavel(
        str(executavel or "").removesuffix(".exe")
    ) + ".exe"
    destino = (
        "https://github.com/"
        + quote(owner, safe="-.")
        + "/"
        + quote(nome_repo, safe="._-")
    )
    tag_url = quote(tag, safe="._-")
    executavel_url = quote(executavel, safe="._-")
    etiqueta_executavel = (
        executavel.replace("\\", "\\\\")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )
    links = [
        f"- [Página de Releases (Última Versão)]({destino}/releases/latest)",
        (
            f"- [Baixar Executável (`{etiqueta_executavel}` — `{tag}`)]"
            f"({destino}/releases/download/{tag_url}/{executavel_url})"
        ),
        (
            f"- [Código-fonte (`.zip` — `{tag}`)]"
            f"({destino}/archive/refs/tags/{tag_url}.zip)"
        ),
        (
            f"- [Código-fonte (`.tar.gz` — `{tag}`)]"
            f"({destino}/archive/refs/tags/{tag_url}.tar.gz)"
        ),
    ]
    return newline.join(
        [MARCADOR_INICIO, "### Downloads", "", *links, MARCADOR_FIM]
    )


def _ultimo_par_de_marcadores(conteudo):
    inicios = [
        (match.start(), match.end())
        for match in re.finditer(re.escape(MARCADOR_INICIO), conteudo)
    ]
    fins = [
        (match.start(), match.end())
        for match in re.finditer(re.escape(MARCADOR_FIM), conteudo)
    ]
    pares = [
        (inicio, fim)
        for inicio in inicios
        for fim in fins
        if fim[0] >= inicio[1]
    ]
    if not pares:
        return None
    inicio, fim = max(pares, key=lambda par: par[0][0])
    return inicio[0], fim[1]


def _atualizar_conteudo_readme(
    conteudo, repositorio, executavel, tag, titulo_projeto
):
    conteudo = str(conteudo or "")
    newline = "\r\n" if "\r\n" in conteudo else "\n"
    secao = _gerar_secao_links(repositorio, executavel, tag, newline)
    par = _ultimo_par_de_marcadores(conteudo)
    if par:
        inicio, fim = par
        return conteudo[:inicio] + secao + conteudo[fim:]
    if not conteudo.strip():
        titulo = str(titulo_projeto or "Projeto").strip() or "Projeto"
        return f"# {titulo}{newline}{newline}{secao}{newline}"
    prefixo = conteudo
    if not prefixo.endswith(("\n", "\r")):
        prefixo += newline
    if not prefixo.endswith(newline + newline):
        prefixo += newline
    return prefixo + secao + newline


def _atualizar_readme_release(
    caminho_readme, repositorio, executavel, tag, titulo_projeto
):
    caminho = Path(caminho_readme)
    if caminho.is_symlink():
        raise ValueError("O README de release não pode ser um link simbólico.")
    if caminho.is_file():
        with caminho.open("r", encoding="utf-8", newline="") as arquivo:
            conteudo = arquivo.read()
    else:
        conteudo = ""
    atualizado = _atualizar_conteudo_readme(
        conteudo, repositorio, executavel, tag, titulo_projeto
    )
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        arquivo.write(atualizado)
    return str(caminho)


def _main():
    parser = argparse.ArgumentParser(
        description="Atualiza os links de release delimitados no README."
    )
    parser.add_argument("--readme", required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--executable", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--title", required=True)
    args = parser.parse_args()
    _atualizar_readme_release(
        args.readme,
        args.repository,
        args.executable,
        args.tag,
        args.title,
    )


if __name__ == "__main__":
    _main()
'''


def _validar_repositorio(repositorio: str) -> tuple[str, str]:
    partes = str(repositorio or "").strip().split("/")
    if (
        len(partes) != 2
        or not _OWNER_RE.fullmatch(partes[0])
        or not _REPO_RE.fullmatch(partes[1])
        or partes[1].endswith(".")
    ):
        raise ValueError("O destino precisa estar no formato owner/repo válido.")
    return partes[0], partes[1]


def normalizar_nome_executavel(nome: str) -> str:
    """Usa o mesmo nome de artefato que o workflow publica no GitHub."""
    valor = str(nome or "").strip()
    if (
        not valor
        or valor in {".", ".."}
        or any(caractere in valor for caractere in _NOME_INVALIDO)
        or any(ord(caractere) < 32 for caractere in valor)
    ):
        raise ValueError("O nome do executável contém caracteres inválidos.")
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", valor).strip(".-") or "app"


def gerar_secao_links(
    repositorio: str,
    executavel: str,
    tag: str,
    *,
    newline: str = "\n",
) -> str:
    owner, nome_repo = _validar_repositorio(repositorio)
    tag = str(tag or "").strip()
    if not _TAG_RE.fullmatch(tag):
        raise ValueError("A tag da versão contém caracteres inválidos.")
    executavel = normalizar_nome_executavel(
        str(executavel or "").removesuffix(".exe")
    ) + ".exe"

    destino = (
        "https://github.com/"
        + quote(owner, safe="-.")
        + "/"
        + quote(nome_repo, safe="._-")
    )
    tag_url = quote(tag, safe="._-")
    executavel_url = quote(executavel, safe="._-")
    etiqueta_executavel = (
        executavel.replace("\\", "\\\\")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )
    links = [
        f"- [Página de Releases (Última Versão)]({destino}/releases/latest)",
        (
            f"- [Baixar Executável (`{etiqueta_executavel}` — `{tag}`)]"
            f"({destino}/releases/download/{tag_url}/{executavel_url})"
        ),
        (
            f"- [Código-fonte (`.zip` — `{tag}`)]"
            f"({destino}/archive/refs/tags/{tag_url}.zip)"
        ),
        (
            f"- [Código-fonte (`.tar.gz` — `{tag}`)]"
            f"({destino}/archive/refs/tags/{tag_url}.tar.gz)"
        ),
    ]
    return newline.join(
        [MARCADOR_INICIO, "### Downloads", "", *links, MARCADOR_FIM]
    )


def _ultimo_par_de_marcadores(conteudo: str) -> tuple[int, int] | None:
    inicios = [
        (match.start(), match.end())
        for match in re.finditer(re.escape(MARCADOR_INICIO), conteudo)
    ]
    fins = [
        (match.start(), match.end())
        for match in re.finditer(re.escape(MARCADOR_FIM), conteudo)
    ]
    pares = [
        (inicio, fim)
        for inicio in inicios
        for fim in fins
        if fim[0] >= inicio[1]
    ]
    if not pares:
        return None
    inicio, fim = max(pares, key=lambda par: par[0][0])
    return inicio[0], fim[1]


def atualizar_conteudo_readme(
    conteudo: str,
    repositorio: str,
    executavel: str,
    tag: str,
    titulo_projeto: str,
) -> str:
    """Substitui a última seção válida ou acrescenta uma nova ao final."""
    conteudo = str(conteudo or "")
    newline = "\r\n" if "\r\n" in conteudo else "\n"
    secao = gerar_secao_links(
        repositorio,
        executavel,
        tag,
        newline=newline,
    )
    par = _ultimo_par_de_marcadores(conteudo)
    if par:
        inicio, fim = par
        return conteudo[:inicio] + secao + conteudo[fim:]

    if not conteudo.strip():
        titulo = str(titulo_projeto or "Projeto").strip() or "Projeto"
        return f"# {titulo}{newline}{newline}{secao}{newline}"

    prefixo = conteudo
    if not prefixo.endswith(("\n", "\r")):
        prefixo += newline
    if not prefixo.endswith(newline + newline):
        prefixo += newline
    return prefixo + secao + newline


def atualizar_readme_release(
    caminho_readme: str | Path,
    repositorio: str,
    executavel: str,
    tag: str,
    titulo_projeto: str,
) -> str:
    """Atualiza um README preservando o conteúdo externo aos marcadores."""
    caminho = Path(caminho_readme)
    if caminho.is_symlink():
        raise ValueError("O README de release não pode ser um link simbólico.")
    if caminho.is_file():
        with caminho.open("r", encoding="utf-8", newline="") as arquivo:
            conteudo = arquivo.read()
    else:
        conteudo = ""
    atualizado = atualizar_conteudo_readme(
        conteudo,
        repositorio,
        executavel,
        tag,
        titulo_projeto,
    )
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        arquivo.write(atualizado)
    return str(caminho)


def _main() -> None:
    parser = argparse.ArgumentParser(
        description="Atualiza os links de release delimitados no README."
    )
    parser.add_argument("--readme", required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--executable", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--title", required=True)
    args = parser.parse_args()
    atualizar_readme_release(
        args.readme,
        args.repository,
        args.executable,
        args.tag,
        args.title,
    )


if __name__ == "__main__":
    _main()
