"""Reconhecimento de endereços sem dependência do motor web ou de Qt."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import quote_plus, urlsplit

DEFAULT_SEARCH_ENGINE = "Google"
SEARCH_ENGINES = {
    "Google": "https://www.google.com/search?q={query}",
    "DuckDuckGo": "https://duckduckgo.com/?q={query}",
    "Brave": "https://search.brave.com/search?q={query}",
    "Bing": "https://www.bing.com/search?q={query}",
}

_LABEL_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE
)
_TLD_RE = re.compile(
    r"^(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})$", re.IGNORECASE
)
_EXPLICIT_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_FILE_SUFFIXES = {
    "c", "cc", "cpp", "cs", "css", "csv", "go", "h", "html", "java",
    "js", "json", "jsx", "md", "py", "rb", "rs", "sh", "sql", "svg",
    "toml", "ts", "tsx", "txt", "xml", "yaml", "yml",
}


def _valid_port(parsed) -> bool:
    try:
        return parsed.port is None or 1 <= parsed.port <= 65535
    except ValueError:
        return False


def _valid_host(host: str | None) -> tuple[bool, bool]:
    """Retorna se o host é válido e se é local/IP."""
    if not host:
        return False, False
    candidate = host.rstrip(".")
    if candidate.lower() == "localhost":
        return True, True
    try:
        ipaddress.ip_address(candidate)
        return True, True
    except ValueError:
        pass
    try:
        ascii_host = candidate.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return False, False
    labels = ascii_host.split(".")
    if len(labels) < 2 or any(
        not _LABEL_DOMAIN_RE.fullmatch(label) for label in labels
    ):
        return False, False
    if not _TLD_RE.fullmatch(labels[-1]):
        return False, False
    return True, False


def is_http_url(value: str) -> bool:
    """Aceita apenas URLs HTTP(S), sem credenciais embutidas."""
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return False
    try:
        parsed = urlsplit(value.strip())
    except (TypeError, ValueError):
        return False
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or parsed.username is not None
        or parsed.password is not None
        or not _valid_port(parsed)
    ):
        return False
    valid, _ = _valid_host(parsed.hostname)
    return valid


def criar_url_busca(value: str, search_engine: str = DEFAULT_SEARCH_ENGINE) -> str:
    """Monta uma busca usando um dos buscadores suportados."""
    template = SEARCH_ENGINES.get(search_engine, SEARCH_ENGINES[DEFAULT_SEARCH_ENGINE])
    return template.format(query=quote_plus((value or "").strip()))


def resolve_browser_address(
    value: str,
    search_engine: str = DEFAULT_SEARCH_ENGINE,
    *,
    search_if_invalid: bool = False,
) -> str | None:
    """Normaliza endereço web e, quando permitido, transforma texto em busca."""
    text = (value or "").strip()
    if not text:
        return None
    busca_forcada = text.startswith("//")
    if busca_forcada:
        text = text[2:].strip()
    if not text:
        return None
    if _EXPLICIT_SCHEME_RE.match(text):
        if is_http_url(text):
            return text
        return (
            criar_url_busca(text, search_engine)
            if busca_forcada or search_if_invalid
            else None
        )
    if not any(char.isspace() for char in text):
        try:
            parsed = urlsplit(f"//{text}")
        except ValueError:
            parsed = None
        if (
            parsed is not None
            and parsed.username is None
            and parsed.password is None
            and _valid_port(parsed)
        ):
            valid, is_local = _valid_host(parsed.hostname)
            if valid:
                scheme = "http" if is_local else "https"
                return f"{scheme}://{text}"
    if busca_forcada or search_if_invalid:
        return criar_url_busca(text, search_engine)
    return None


def navegador_endereco_confirmado(
    value: str, search_engine: str = DEFAULT_SEARCH_ENGINE
) -> str | None:
    """Classifica endereços na BarraCentral sem capturar comandos do editor."""
    text = (value or "").strip()
    if not text or text[0] in "@*#$>:":
        return None
    if text.startswith("//"):
        return resolve_browser_address(
            text, search_engine, search_if_invalid=True
        )
    if _EXPLICIT_SCHEME_RE.match(text):
        return resolve_browser_address(text, search_engine)
    target = resolve_browser_address(text)
    if target is None:
        return None
    try:
        parsed = urlsplit(f"//{text}")
    except ValueError:
        return None
    ultimo_segmento = parsed.path.rsplit("/", 1)[-1] or parsed.hostname or ""
    suffix = ultimo_segmento.rsplit(".", 1)[-1].lower()
    return None if suffix in _FILE_SUFFIXES else target

