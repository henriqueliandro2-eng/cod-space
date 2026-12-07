# 📁 _PAINEL_DIREITO_/Ias/ias_Config.py

import json
import os
import pathlib
from PySide6.QtCore import QSettings
from LOG_.log import log

try:
    from CONFIGURA_ import PASTA_IA as _PASTA_IA, PASTA_APPDATA as _PASTA_APPDATA
except Exception:
    _PASTA_IA = ""
    _PASTA_APPDATA = ""


def _pasta_ia() -> "pathlib.Path":
    """Retorna AppData/ia/ — pasta com defaults do PainelIA."""
    return pathlib.Path(_PASTA_IA)


def _carregar_json_ia(nome: str):
    """Lê um JSON de AppData/ia/<nome>. Retorna None em qualquer falha."""
    p = _pasta_ia() / nome
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return None
# Prompt adicional do usuário (deixado vazio por padrão — _SYSTEM_BASE em painel_ia.py já é completo).
# O usuário pode inserir instruções extras via ⚙ Configurações.
DEFAULT_SYSTEM_PROMPT = ""

DEFAULT_CONFIG = {
    "provedor":      "rede",
    "chave_rede":    "",
    "base_url":      "https://openrouter.ai/api/v1",
    "ollama_url":    "http://localhost:11434",
    "modelo":        "openai/gpt-4o-mini",
    "modelo_or":     "openai/gpt-4o-mini",
    "modelo_ol":     "llama3",
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "max_tokens":    4096,
}

# Papéis disponíveis — (chave_interna, rótulo_exibição)
PAPEIS_DISPONIVEIS = [
    ("principal",    "Principal"),
    ("hen",         "hen?"),
    ("planejador",   "Planer"),
    ("critico",      "Crítico"),
    ("nucleo",       "Núcleo"),
    ("documentador", "Document."),
    ("exportar",     "Exportar"),
]

def _pasta_config() -> pathlib.Path:
    """Compatibilidade interna: configurações de provedores ficam em ia/."""
    return _pasta_ia()


def _arquivos_provedores_legados() -> tuple[pathlib.Path, ...]:
    """Locais de arquivo antigos conhecidos; não consulta QSettings.fileName()."""
    candidatos = []
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        candidatos.append(pathlib.Path(xdg) / "AIIDE" / "ias_provedores.json")
    else:
        candidatos.append(
            pathlib.Path.home() / ".config" / "AIIDE" / "ias_provedores.json"
        )
    roaming = os.environ.get("APPDATA")
    if roaming:
        candidatos.append(
            pathlib.Path(roaming) / "AIIDE" / "ias_provedores.json"
        )
    if _PASTA_APPDATA:
        candidatos.append(
            pathlib.Path(_PASTA_APPDATA) / "ias_provedores.json"
        )
    return tuple(dict.fromkeys(candidatos))

# ── Perguntas (arquivo próprio — nunca QSettings) ────────────────────

def carregar_perguntas() -> list:
    """
    Carrega perguntas em ordem de prioridade:
      1. AppData/ia/perguntas_usuario.json  (edições salvas pelo usuário)
      2. AppData/ia/perguntas.json           (defaults de fábrica)
      3. Lista vazia
    Nunca usa QSettings.
    """
    dados = _carregar_json_ia("perguntas_usuario.json")
    if isinstance(dados, list) and dados:
        return dados
    dados = _carregar_json_ia("perguntas.json")
    if isinstance(dados, list):
        return dados
    return []


def salvar_perguntas(perguntas: list) -> None:
    """Grava as perguntas editadas em AppData/ia/perguntas_usuario.json."""
    p = _pasta_ia() / "perguntas_usuario.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(perguntas, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass



# ── Config legado (system prompt, etc.) ───────────────────────────────────────

def carregar_config() -> dict:
    settings = QSettings("AIIDE", "config")
    cfg = dict(DEFAULT_CONFIG)
    saved = settings.value("config")
    if isinstance(saved, dict):
        # migração: chave antiga → chave nova
        if "openrouter_key" in saved and "chave_rede" not in saved:
            saved["chave_rede"] = saved.pop("openrouter_key")
            settings.setValue("config", saved)
        cfg.update(saved)

    # system_prompt: carrega do arquivo se ainda vazio no QSettings
    if not cfg.get("system_prompt"):
        dados_sp = _carregar_json_ia("system_prompt.json")
        if isinstance(dados_sp, dict):
            cfg["system_prompt"] = dados_sp.get("texto", "")
            cfg["max_tokens"] = dados_sp.get("max_tokens", cfg["max_tokens"])

    # perguntas: SEMPRE lidas de arquivo (nunca do QSettings)
    cfg["perguntas_predefinidas"] = carregar_perguntas()

    return cfg

def salvar_config(cfg: dict) -> None:
    settings = QSettings("AIIDE", "config")
    # perguntas têm arquivo próprio — nunca salvar no QSettings
    para_salvar = {k: v for k, v in cfg.items() if k != "perguntas_predefinidas"}
    settings.setValue("config", para_salvar)

# ── Gerenciador de provedores ─────────────────────────────────────────────────

# ⚠️  except genérico vazio
def carregar_provedores() -> dict:
    """Carrega lista de provedores e mapa de papéis do JSON persistido."""
    p = _pasta_config() / "ias_provedores.json"
    from COMPARTILHADO_.APPDATA import appdata
    caminho = pathlib.Path(appdata.caminho_leitura(
        str(p), *(str(path) for path in _arquivos_provedores_legados()),
        validar_json=True,
    ))
    if caminho != p:
        caminho = pathlib.Path(
            appdata.copiar_arquivo_legado(
                str(p), str(caminho), validar_json=True
            )
        )
    if caminho.exists():
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            # garante que todos os papéis existem (compatibilidade futura)
            papeis = dados.setdefault("papeis", {})
            for papel, _ in PAPEIS_DISPONIVEIS:
                papeis.setdefault(papel, [])

            return dados

        except Exception as exc:
            log.erro("ias_Config.py", "carregar_provedores", str(exc))

    return {

        "provedores": [],
        "papeis": {papel: [] for papel, _ in PAPEIS_DISPONIVEIS},
    }

def salvar_provedores(dados: dict) -> None:
    """Persiste lista de provedores e mapa de papéis no JSON."""
    p = _pasta_config() / "ias_provedores.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")

# ── URLs e modelos customizados (salvos pelo usuário) ─────────────────────────

def carregar_urls_modelos_custom() -> dict:
    """
    Retorna dict com URLs e modelos extras salvos pelo usuário, organizados
    por nome de plataforma.
    Formato: { "OpenRouter": { "urls": [...], "modelos": [...] }, ... }
    """
    dados = _carregar_json_ia("urls_modelos_custom.json")
    if isinstance(dados, dict):
        return dados
    return {}

def salvar_urls_modelos_custom(dados: dict) -> None:
    """Persiste URLs e modelos customizados em AppData/ia/urls_modelos_custom.json."""
    p = _pasta_ia() / "urls_modelos_custom.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

def provedor_para_papel(papel: str) -> list:
    """Retorna lista ordenada de dicts de provedor para o papel (1° primeiro).

    Retorna lista vazia se nenhum provedor estiver configurado para o papel.
    O chamador deve fazer fallback para o config legado se a lista for vazia.

    Cada dict tem: id, nome, tipo, base_url, modelo, chave
    """
    dados = carregar_provedores()
    ids_ordenados: list = dados.get("papeis", {}).get(papel, [])
    mapa = {p["id"]: p for p in dados.get("provedores", [])}

    return [mapa[i] for i in ids_ordenados if i in mapa]
