"""Configuração do build guardada dentro de cada projeto."""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path

from LOG_.log import log
from COMPARTILHADO_.versionamento import obter_versao_atual

_ARQ = "executavel.config"
_PADRAO = {
    "nome": "",
    "versao": "0.1.0",
    "release_externo": False,
    "repo_externo": "",
    "pasta_repo_externo": "",
    "icone": "",
    "ponto_entrada": "main.py",
    "modo": "executavel",
    "onefile": False,
    "console": False,
    "dependencias": [],
    "add_data": [],
    "hidden_imports": [],
    "collect_submodules": [],
    "collect_all": [],
    "requirements_extra": [],
    "arquivos_extra": [],
}

_PADRAO_RELEASE = {
    "nome": "",
    "versao": "0.1.0",
    "icone": "",
    "ponto_entrada": "main.py",
    "modo": "release",
    "console": False,
    "dependencias": [],
    "requirements": [],
    "hidden_imports": [],
    "collect_submodules": [],
    "collect_all": [],
    "extra_deps": [],
    "add_data": [],
    "release_externo": False,
    "repo_externo": "",
    "pasta_repo_externo": "",
}

_CAMPOS_LEVES_RELEASE = (
    "nome",
    "versao",
    "ponto_entrada",
    "icone",
    "hidden_imports",
    "release_externo",
    "repo_externo",
    "pasta_repo_externo",
    "console",
)

_CAMPOS_BUILD_RELEASE = (
    "hidden_imports",
    "collect_submodules",
    "collect_all",
    "extra_deps",
    "add_data",
)

_PADRAO_VERSAO = re.compile(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?\Z")
_NOME_REPO_EXTERNO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")


def obter_arquivo_config(caminho_projeto: str) -> str:
    return str(Path(caminho_projeto).resolve() / ".hen" / "executavel" / "executavel.json")


def obter_arquivo_config_release(caminho_projeto: str) -> str:
    return str(Path(caminho_projeto).resolve() / ".hen" / "release" / "release.json")


def nome_repo_externo_valido(nome: str) -> bool:
    texto = str(nome or "").strip()
    return bool(
        _NOME_REPO_EXTERNO.fullmatch(texto)
        and texto not in {".", ".."}
        and not texto.endswith(".")
    )


def slug_repo_externo(nome: str) -> str:
    """Gera um identificador GitHub válido a partir do nome exibido do app."""
    texto = unicodedata.normalize("NFKD", str(nome or ""))
    texto = texto.encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"[^A-Za-z0-9._-]+", "-", texto).strip(".-_")
    texto = re.sub(r"-{2,}", "-", texto)
    texto = re.sub(r"^[^A-Za-z0-9]+", "", texto)
    texto = texto[:100].rstrip(".-_").lower()
    return texto or "app"


def obter_pasta_repo_externo(caminho_projeto: str, nome: str) -> str:
    if not nome_repo_externo_valido(nome):
        return ""
    raiz = Path(caminho_projeto).resolve()
    return str(raiz.parent / f"{str(nome).strip()}-release")


def _versao_inicial(caminho_projeto: str) -> str:
    versao = obter_versao_atual(
        str(Path(caminho_projeto).resolve()),
        consultar_git=False,
    )
    sem_v = versao[1:] if versao[:1].casefold() == "v" else versao
    return sem_v if _PADRAO_VERSAO.fullmatch(sem_v) else _PADRAO["versao"]


def ler_versao_projeto(caminho_projeto: str) -> str:
    """Lê VERSION como fonte canônica, removendo o prefixo v/V."""
    return _versao_inicial(caminho_projeto)


def _defaults(caminho_projeto: str) -> dict:
    dados = copy.deepcopy(_PADRAO)
    raiz = Path(caminho_projeto).resolve()
    dados["nome"] = raiz.name or "app"
    dados["versao"] = _versao_inicial(str(raiz))
    return dados


def ler_config_executavel_se_existir(caminho_projeto: str) -> dict:
    """Lê a configuração sem criar arquivos ao apenas abrir/trocar de projeto."""
    arquivo = Path(obter_arquivo_config(caminho_projeto))
    dados = _defaults(caminho_projeto)
    if not arquivo.is_file():
        return dados
    try:
        salvo = json.loads(arquivo.read_text(encoding="utf-8"))
        if isinstance(salvo, dict):
            dados.update(salvo)
    except (OSError, json.JSONDecodeError) as exc:
        log.erro(_ARQ, "ler_config_executavel_se_existir", str(exc))
    dados["versao"] = _versao_inicial(caminho_projeto)
    dados["pasta_repo_externo"] = obter_pasta_repo_externo(
        caminho_projeto,
        str(dados.get("repo_externo") or ""),
    )
    return dados


def ler_config_executavel(caminho_projeto: str) -> dict:
    return ler_config_executavel_se_existir(caminho_projeto)


def salvar_config_executavel(caminho_projeto: str, dados: dict) -> str:
    """Grava JSON atomicamente; caminhos de arquivos permanecem relativos ao projeto."""
    if not isinstance(dados, dict):
        raise TypeError("A configuração do executável deve ser um objeto.")
    normalizado = copy.deepcopy(dados)
    normalizado["versao"] = _versao_inicial(caminho_projeto)
    normalizado["pasta_repo_externo"] = obter_pasta_repo_externo(
        caminho_projeto,
        str(normalizado.get("repo_externo") or ""),
    )
    arquivo = Path(obter_arquivo_config(caminho_projeto))
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    fd, temporario = tempfile.mkstemp(prefix=".executavel-", suffix=".json", dir=arquivo.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(normalizado, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporario, arquivo)
    except Exception:
        try:
            os.unlink(temporario)
        except OSError:
            pass
        raise
    log.ok(_ARQ, "salvar_config_executavel", f"Configuração salva em {arquivo}")
    return str(arquivo)


def salvar_campos_auto(caminho_projeto: str, campos: dict) -> dict:
    """Atualiza somente os campos calculados pela análise do projeto."""
    permitidos = {
        "dependencias", "add_data", "hidden_imports",
        "collect_submodules", "collect_all",
    }
    config = ler_config_executavel(caminho_projeto)
    config.update({chave: valor for chave, valor in campos.items() if chave in permitidos})
    salvar_config_executavel(caminho_projeto, config)
    return config


def salvar_campos_auto_release(
    caminho_projeto: str,
    campos: dict,
    requirements_atuais: list[str] | None = None,
) -> dict:
    """Atualiza a análise automática e os requirements exclusivos do Release."""
    permitidos = {
        "dependencias",
        "add_data",
        "hidden_imports",
        "collect_submodules",
        "collect_all",
    }
    config = ler_config_release_se_existir(caminho_projeto)
    for chave, valor in campos.items():
        if chave not in permitidos:
            continue
        if chave in _CAMPOS_BUILD_RELEASE:
            if chave == "collect_all" and not valor:
                continue
            config[chave] = _mesclar_listas(config.get(chave), valor)
        else:
            config[chave] = valor

    detectados = [
        str(item).strip()
        for item in campos.get("dependencias", [])
        if str(item).strip()
    ]
    atuais = (
        requirements_atuais
        if requirements_atuais is not None
        else config.get("requirements", [])
    )
    atuais = [
        str(item).strip()
        for item in (atuais or [])
        if str(item).strip()
    ]

    from _MOTORES_.EXECUTAVEL.requirements import (
        nomes_distribuicao_requisitos,
    )

    resultado: list[str] = []
    nomes_vistos: set[str] = set()
    linhas_vistas: set[str] = set()
    for linha in (*detectados, *atuais):
        nomes = nomes_distribuicao_requisitos([linha])
        chaves = {nome.casefold() for nome in nomes}
        if (chaves and chaves & nomes_vistos) or linha.casefold() in linhas_vistas:
            continue
        resultado.append(linha)
        nomes_vistos.update(chaves)
        linhas_vistas.add(linha.casefold())

    config["requirements"] = resultado
    salvar_config_release(caminho_projeto, config)
    return config


def _requisitos_locais(caminho_projeto: str, config_local: dict) -> list[str]:
    arquivo = Path(caminho_projeto).resolve() / ".hen" / "executavel" / "requirements.txt"
    try:
        linhas = arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        linhas = [
            *config_local.get("dependencias", []),
            *config_local.get("requirements_extra", []),
        ]
    return [str(linha).strip() for linha in linhas if str(linha).strip()]


def _lista_config(valor) -> list:
    if not isinstance(valor, (list, tuple)):
        return []
    return copy.deepcopy(list(valor))


def _mesclar_listas(*listas) -> list:
    resultado = []
    vistos = set()
    for lista in listas:
        for item in _lista_config(lista):
            if isinstance(item, str):
                item = item.strip()
                if not item:
                    continue
            chave = json.dumps(item, ensure_ascii=False, sort_keys=True)
            if chave not in vistos:
                vistos.add(chave)
                resultado.append(item)
    return resultado


def _config_release_leve(caminho_projeto: str, config_local: dict) -> dict:
    """Cria a configuração remota sem copiar os arquivos referenciados."""
    raiz = Path(caminho_projeto).resolve()
    resultado = {
        chave: copy.deepcopy(config_local[chave])
        for chave in _CAMPOS_LEVES_RELEASE
        if chave in config_local
    }
    resultado.update({
        "requirements": _requisitos_locais(str(raiz), config_local),
        "hidden_imports": _lista_config(config_local.get("hidden_imports")),
        "collect_submodules": _lista_config(
            config_local.get("collect_submodules")
        ),
        "collect_all": _mesclar_listas(
            config_local.get("collect_all"),
            config_local.get("extra_deps"),
            config_local.get("requirements_extra"),
        ),
        "extra_deps": _mesclar_listas(
            config_local.get("extra_deps"),
            config_local.get("requirements_extra"),
        ),
        "add_data": _lista_config(config_local.get("add_data")),
        "versao": _versao_inicial(str(raiz)),
        "modo": "release",
    })
    resultado.setdefault("nome", raiz.name or "app")
    resultado.setdefault("versao", _versao_inicial(str(raiz)))
    resultado.setdefault("ponto_entrada", "main.py")
    resultado.setdefault("icone", "")
    resultado.setdefault("release_externo", False)
    resultado.setdefault("repo_externo", "")
    resultado["pasta_repo_externo"] = obter_pasta_repo_externo(
        str(raiz), str(resultado.get("repo_externo") or "")
    )
    return resultado


def ler_config_release_se_existir(caminho_projeto: str) -> dict:
    """Lê somente .hen/release/release.json; não consulta a configuração local."""
    raiz = Path(caminho_projeto).resolve()
    dados = copy.deepcopy(_PADRAO_RELEASE)
    dados["nome"] = raiz.name or "app"
    dados["versao"] = _versao_inicial(str(raiz))
    arquivo = Path(obter_arquivo_config_release(str(raiz)))
    if arquivo.is_file():
        try:
            salvo = json.loads(arquivo.read_text(encoding="utf-8"))
            if isinstance(salvo, dict):
                dados.update(salvo)
        except (OSError, json.JSONDecodeError) as exc:
            log.erro(_ARQ, "ler_config_release_se_existir", str(exc))
    dados["versao"] = _versao_inicial(str(raiz))
    requisitos = dados.get("requirements", [])
    dados["requirements"] = (
        [str(item).strip() for item in requisitos if str(item).strip()]
        if isinstance(requisitos, list)
        else []
    )
    for campo in _CAMPOS_BUILD_RELEASE:
        dados[campo] = _lista_config(dados.get(campo))
    dados["pasta_repo_externo"] = obter_pasta_repo_externo(
        str(raiz), str(dados.get("repo_externo") or "")
    )
    dados["modo"] = "release"
    return dados


def salvar_config_release(caminho_projeto: str, dados: dict) -> str:
    """Salva a configuração remota e sua lista independente de requirements."""
    if not isinstance(dados, dict):
        raise TypeError("A configuração do release deve ser um objeto.")
    normalizado = copy.deepcopy(dados)
    normalizado["modo"] = "release"
    normalizado["versao"] = _versao_inicial(caminho_projeto)
    normalizado["pasta_repo_externo"] = obter_pasta_repo_externo(
        caminho_projeto,
        str(normalizado.get("repo_externo") or ""),
    )
    requisitos = normalizado.get("requirements", [])
    if not isinstance(requisitos, list):
        raise TypeError("A lista requirements do release deve ser uma lista.")
    normalizado["requirements"] = [
        str(item).strip() for item in requisitos if str(item).strip()
    ]
    arquivo = Path(obter_arquivo_config_release(caminho_projeto))
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    fd, temporario = tempfile.mkstemp(
        prefix=".release-", suffix=".json", dir=arquivo.parent
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(normalizado, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporario, arquivo)
        requisitos_path = arquivo.parent / "requirements.txt"
        requisitos_tmp = requisitos_path.with_suffix(".txt.tmp")
        requisitos_tmp.write_text(
            "\n".join(normalizado["requirements"])
            + ("\n" if normalizado["requirements"] else ""),
            encoding="utf-8",
        )
        os.replace(requisitos_tmp, requisitos_path)
    except Exception:
        try:
            os.unlink(temporario)
        except OSError:
            pass
        raise
    log.ok(_ARQ, "salvar_config_release", f"Configuração salva em {arquivo}")
    return str(arquivo)


def garantir_config_release(caminho_projeto: str) -> dict:
    """Cria release.json na primeira entrada com as opções locais de build."""
    arquivo = Path(obter_arquivo_config_release(caminho_projeto))
    if arquivo.is_file():
        return ler_config_release_se_existir(caminho_projeto)
    local = ler_config_executavel_se_existir(caminho_projeto)
    release = _config_release_leve(caminho_projeto, local)
    salvar_config_release(caminho_projeto, release)
    return release


def garantir_config_build_release(caminho_projeto: str) -> dict:
    """Completa a configuração PyInstaller do Release antes de publicar."""
    raiz = Path(caminho_projeto).resolve()
    atual = ler_config_release_se_existir(str(raiz))
    original = copy.deepcopy(atual)
    local = ler_config_executavel_se_existir(str(raiz))

    detectar = any(
        not atual.get(campo)
        for campo in ("collect_submodules", "add_data")
    )
    detectados = {}
    if detectar:
        from _MOTORES_.EXECUTAVEL.exec_local.analise import analisar_projeto

        detectados = analisar_projeto(
            str(raiz),
            requirements_extra=(
                local.get("requirements_extra")
                or local.get("extra_deps")
                or []
            ),
            modo="release",
        )

    for campo in _CAMPOS_BUILD_RELEASE:
        listas = [atual.get(campo), local.get(campo)]
        if campo == "collect_all":
            listas.extend((
                atual.get("extra_deps"),
                local.get("extra_deps"),
                local.get("requirements_extra"),
            ))
        listas.append(detectados.get(campo))
        atual[campo] = _mesclar_listas(*listas)
    atual["extra_deps"] = _mesclar_listas(
        atual.get("extra_deps"),
        local.get("extra_deps"),
        local.get("requirements_extra"),
    )

    arquivo_perfis = raiz / "_NUCLEO_" / "perfis_motores.json"
    loader_motores = raiz / "_NUCLEO_" / "APP" / "motor_loader.py"
    if loader_motores.is_file() and not arquivo_perfis.is_file():
        raise FileNotFoundError(
            "O projeto contém motor_loader.py, mas está sem "
            "_NUCLEO_/perfis_motores.json."
        )
    if arquivo_perfis.is_file():
        origem_esperada = arquivo_perfis.resolve()
        item_perfis = None
        for item in atual["add_data"]:
            if not isinstance(item, dict) or not item.get("origem"):
                continue
            origem = Path(str(item["origem"]))
            if not origem.is_absolute():
                origem = raiz / origem
            try:
                corresponde = origem.resolve() == origem_esperada
            except OSError:
                corresponde = False
            if corresponde:
                item_perfis = item
                break
        if item_perfis is None:
            atual["add_data"].append({
                "origem": "_NUCLEO_/perfis_motores.json",
                "destino": "_NUCLEO_",
            })
        else:
            item_perfis["destino"] = "_NUCLEO_"

    if atual != original:
        salvar_config_release(str(raiz), atual)
    return atual


def copiar_config_local_para_release(caminho_projeto: str) -> dict:
    """Sincroniza o build local sem apagar metadados já editados no Release."""
    local = ler_config_executavel_se_existir(caminho_projeto)
    release = _config_release_leve(caminho_projeto, local)
    atual = ler_config_release_se_existir(caminho_projeto)
    for campo in ("nome", "versao"):
        valor_atual = str(atual.get(campo) or "").strip()
        if valor_atual:
            release[campo] = atual[campo]
    for campo in ("release_externo", "repo_externo"):
        release[campo] = atual.get(campo, release.get(campo))
    for campo in _CAMPOS_BUILD_RELEASE:
        release[campo] = _mesclar_listas(
            atual.get(campo),
            release.get(campo),
        )
    salvar_config_release(caminho_projeto, release)
    return garantir_config_build_release(caminho_projeto)
