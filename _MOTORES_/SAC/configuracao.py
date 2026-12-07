"""Preferências globais do SAC, persistidas na pasta de configuração da IDE."""

from __future__ import annotations

import json
import os
from pathlib import Path
from threading import RLock
from typing import Any

_PADRAO = {
    "indice": {
        "extensoes_texto": [
            ".py", ".md", ".txt", ".rst", ".html", ".htm", ".css", ".scss",
            ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml", ".toml",
            ".sh", ".bat", ".sql",
        ],
        "pastas_ignorar": [],
    },
    "formatar": {
        "pastas_fixas_ignorar": [
            ".git", ".hen", ".venv", "venv", "env", "__pycache__",
            "node_modules", ".mypy_cache", ".pytest_cache",
        ],
        "pastas_ignorar": [],
        "arquivos_ignorar": [],
        "palavras_pulo_linha": ["return", "raise", "yield"],
        "stdlib_modulos": [],
        "prefixos_modulos_locais": ["_", "APP"],
    },
    "documentador": {
        "extensoes_docaveis": [
            ".py", ".md", ".txt", ".rst", ".html", ".htm", ".css", ".scss",
            ".js", ".ts", ".jsx", ".tsx", ".json", ".yaml", ".yml", ".toml",
            ".sh", ".bat", ".sql",
        ],
        "min_arquivos_pasta": 1,
        "system_prompt_docstrings": (
            "Você é um assistente técnico que escreve docstrings Google em "
            "português. Responda apenas com a docstring."
        ),
    },
    "diagnostico": {"limite_linhas_funcao": 50},
}

_instancia: "ConfiguracaoSAC | None" = None
_lock = RLock()


def _caminho_configuracao() -> Path:
    from CONFIGURA_ import PASTA_CONFIGURACOES

    return Path(PASTA_CONFIGURACOES) / "sac.json"


class ConfiguracaoSAC:
    """Leitura e gravação segura das preferências globais do SAC."""

    def __init__(self, caminho: Path | None = None):
        self._caminho = caminho or _caminho_configuracao()
        self._dados = self._carregar()

    def _carregar(self) -> dict[str, Any]:
        dados = json.loads(json.dumps(_PADRAO))
        try:
            salvo = json.loads(self._caminho.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return dados
        except (OSError, json.JSONDecodeError) as exc:
            from LOG_.log import log
            log.erro("configuracao.py", "_carregar", str(exc))
            return dados

        if isinstance(salvo, dict):
            for secao, valores in salvo.items():
                if isinstance(valores, dict):
                    dados.setdefault(secao, {}).update(valores)
        return dados

    def obter(self, secao: str, chave: str, padrao=None):
        return self._dados.get(secao, {}).get(chave, padrao)

    def salvar(self, valores: dict[str, Any]) -> None:
        for secao, campos in valores.items():
            if isinstance(campos, dict):
                self._dados.setdefault(secao, {}).update(campos)
        self._caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = self._caminho.with_suffix(".json.tmp")
        temporario.write_text(
            json.dumps(self._dados, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporario, self._caminho)


def sac_config_global() -> ConfiguracaoSAC:
    """Retorna o gerenciador único das preferências SAC."""
    global _instancia
    with _lock:
        if _instancia is None:
            _instancia = ConfiguracaoSAC()
        return _instancia
