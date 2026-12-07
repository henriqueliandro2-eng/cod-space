"""Formatação simples da conta GitHub apresentada pela interface."""

from urllib.parse import urlparse


def formatar_rotulo_conta(esta_logado: bool, login: str | None) -> str:
    usuario = str(login or "").strip().lstrip("@")
    return f"@{usuario}" if esta_logado and usuario else "Desconectado"


def formatar_tooltip_conta(
    esta_logado: bool,
    login: str | None,
    escopos: list[str] | tuple[str, ...] | None,
    repositorio: str | None,
) -> str:
    usuario = str(login or "").strip().lstrip("@")
    sessao = f"Conta conectada: @{usuario}" if esta_logado and usuario else (
        "Conta GitHub desconectada"
    )
    if escopos is None:
        texto_escopos = "não informados"
    else:
        ativos = sorted(
            {str(escopo).strip() for escopo in escopos if str(escopo).strip()}
        )
        texto_escopos = ", ".join(ativos) if ativos else "nenhum"
    repo = str(repositorio or "").strip() or "não identificado"
    return (
        f"{sessao}\n"
        f"Escopos ativos: {texto_escopos}\n"
        f"Repositório: {repo}"
    )


def extrair_repositorio_github(remoto: str | None) -> str:
    endereco = str(remoto or "").strip()
    if endereco.startswith("git@github.com:"):
        caminho = endereco.partition(":")[2]
    else:
        url = urlparse(endereco)
        if (url.hostname or "").casefold() not in {"github.com", "www.github.com"}:
            return ""
        caminho = url.path
    partes = caminho.strip("/").removesuffix(".git").split("/")
    if len(partes) < 2 or not all(partes[:2]):
        return ""
    return f"{partes[0]}/{partes[1]}"


def extrair_nome_repositorio(remoto: str | None) -> str:
    """Extrai somente o nome do repositório de uma URL de origem Git."""
    endereco = str(remoto or "").strip()
    if not endereco:
        return ""

    if "://" not in endereco and ":" in endereco and not endereco.startswith("/"):
        # Forma SCP do SSH: usuario@host:owner/repo.git
        host, separador, caminho = endereco.partition(":")
        if separador and "/" in caminho and not (
            len(host) == 1 and host.isalpha()
        ):
            endereco = caminho
    else:
        url = urlparse(endereco)
        if url.scheme or url.netloc:
            endereco = url.path

    partes = [
        parte for parte in endereco.replace("\\", "/").strip("/").split("/")
        if parte
    ]
    if not partes:
        return ""
    nome = partes[-1].removesuffix(".git").strip()
    return nome


def formatar_rotulo_repositorio(remoto: str | None) -> str:
    """Formata o seletor sem confundir a pasta local com um remoto."""
    return extrair_nome_repositorio(remoto) or "Nenhum repositório"


def deve_exibir_acoes_repositorio(
    esta_logado: bool,
    possui_remote_origin: bool,
) -> bool:
    """Indica quando a conta pode criar ou vincular um remoto."""
    return bool(esta_logado and not possui_remote_origin)
