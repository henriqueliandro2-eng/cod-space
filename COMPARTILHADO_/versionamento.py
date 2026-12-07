# 📁 COMPARTILHADO_/versionamento.py
"""
Utilitário compartilhado de versionamento para hen IDE.

Gerencia VERSION e CHANGELOG.md do projeto aberto.
Thread-safe: RLock de módulo garante que painel Git, IA e Executável
nunca escrevam simultaneamente nos mesmos arquivos.

Funções públicas:
  criar_changelog_inicial  → publicação inicial (b__git_ui_conta)
  registrar_changelog_commit → Git panel após commit OK (c__git_ui_projeto)
  registrar_commit         → IA após HEN-GIT commit código 0 (ias_handlers)
  registrar_push           → Git panel e IA após push OK
  checar_regressao_versao  → UI do Executável antes de iniciar release
  registrar_release        → Executável após push da tag OK
"""
import os
import re
import subprocess
import threading
import sys
from datetime import datetime

from LOG_.log import log
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
_ARQ  = "versionamento.py"
_lock = threading.RLock()   # reentrant — mesma thread pode chamar funções aninhadas
_RE_SEMVER = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9]\d*|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*))*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?\Z"
)
_RE_VERSAO_TITULO_COMMIT = re.compile(
    r"^\s*(?:release(?:\s*:\s*|\s+))?"
    r"(v?\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)"
    r"(?=$|[\s—–:])",
    re.IGNORECASE,
)


# ── helpers privados ──────────────────────────────────────────────────

def _data_hoje() -> str:
    return datetime.now().strftime("%d/%m/%Y")


def _ler_version(caminho_projeto: str) -> str:
    arq = os.path.join(caminho_projeto, "VERSION")
    try:
        if os.path.exists(arq):
            with open(arq, encoding="utf-8") as arquivo:
                return arquivo.read().strip()
    except Exception:
        pass
    return ""


def obter_versao_aplicativo() -> str:
    """Obtém a versão da própria IDE seguindo a precedência de distribuição."""
    candidatos = []
    if getattr(sys, "frozen", False):
        pasta_bundle = getattr(sys, "_MEIPASS", "")
        if pasta_bundle:
            candidatos.append(os.path.join(pasta_bundle, "VERSION"))

    candidatos.append(
        os.path.join(os.path.dirname(sys.executable), "VERSION")
    )
    candidatos.append(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "VERSION")
    )

    for caminho in candidatos:
        try:
            with open(caminho, encoding="utf-8") as arquivo:
                versao = normalizar_versao(arquivo.read())
        except (OSError, UnicodeDecodeError):
            continue
        if versao:
            return versao
    return ""


def _escrever_version(caminho_projeto: str, versao: str) -> None:
    arq = os.path.join(caminho_projeto, "VERSION")
    with open(arq, "w", encoding="utf-8") as f:
        f.write(versao + "\n")


def _incrementar_patch(versao: str) -> str:
    """v0.1.4 → v0.1.5; retorna vazio para entradas que não são SemVer."""
    return incrementar_versao(versao)


def _nums(versao: str) -> tuple:
    """Chave SemVer ordenável; lança ValueError se a versão for inválida."""
    texto = normalizar_versao(versao)
    if not texto:
        raise ValueError(f"Versão SemVer inválida: {versao!r}")
    partes = _RE_SEMVER.fullmatch(texto[1:])
    major, minor, patch = (int(partes.group(i)) for i in range(1, 4))
    prerelease = partes.group(4)
    if prerelease is None:
        return major, minor, patch, 1, ()
    identificadores = tuple(
        (0, int(item)) if item.isdigit() else (1, item)
        for item in prerelease.split(".")
    )
    return major, minor, patch, 0, identificadores


def normalizar_versao(versao: str) -> str:
    """Valida e normaliza SemVer para a forma vX.Y.Z."""
    texto = str(versao or "").strip()
    if texto[:1].casefold() == "v":
        texto = texto[1:]
    if not _RE_SEMVER.fullmatch(texto):
        return ""
    return f"v{texto}"


def comparar_versoes(versao_a: str, versao_b: str) -> int:
    """Compara duas versões SemVer: -1, 0 ou 1."""
    chave_a = _nums(versao_a)
    chave_b = _nums(versao_b)
    return (chave_a > chave_b) - (chave_a < chave_b)


def incrementar_versao(versao: str, tipo: str = "patch") -> str:
    """Incrementa uma parte SemVer e remove prerelease/build da nova versão."""
    normalizada = normalizar_versao(versao)
    if not normalizada or tipo not in {"major", "minor", "patch"}:
        return ""
    partes = _RE_SEMVER.fullmatch(normalizada[1:])
    major, minor, patch = (int(partes.group(i)) for i in range(1, 4))
    if tipo == "major":
        major += 1
        minor = patch = 0
    elif tipo == "minor":
        minor += 1
        patch = 0
    else:
        patch += 1
    return f"v{major}.{minor}.{patch}"


def _versoes_git(caminho_projeto: str) -> list[str]:
    """Lê tags e mensagens de commit de versão sem alterar o repositório."""
    versoes: list[str] = []
    comandos = (
        (["git", "tag", "--list", "v*"], False),
        (["git", "log", "--all", "--format=%s", "--max-count=5000"], True),
    )
    for argumentos, mensagens in comandos:
        try:
            resultado = subprocess.run(
                argumentos,
                cwd=caminho_projeto,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                **opcoes_processo_sem_console(capturar_saida=True),
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if resultado.returncode:
            continue
        for linha in resultado.stdout.splitlines():
            candidato = linha.strip()
            if mensagens:
                match = _RE_VERSAO_TITULO_COMMIT.match(candidato)
                if not match:
                    continue
                candidato = match.group(1)
            normalizada = normalizar_versao(candidato)
            if normalizada:
                versoes.append(normalizada)
    return versoes


def obter_versao_atual(
    caminho_projeto: str,
    *,
    sincronizar: bool = True,
    consultar_git: bool = True,
) -> str:
    """
    Retorna a maior SemVer válida de VERSION, tags locais e commits de release.

    Se VERSION estiver ausente, inválida ou atrasada, atualiza somente o arquivo
    quando houver uma versão válida de onde reconciliar. Não cria commits.
    """
    if not caminho_projeto or not os.path.isdir(caminho_projeto):
        return ""
    with _lock:
        arquivo = _ler_version(caminho_projeto)
        versao_arquivo = normalizar_versao(arquivo)
        candidatas = ([versao_arquivo] if versao_arquivo else [])
        if consultar_git:
            candidatas.extend(_versoes_git(caminho_projeto))
        if not candidatas:
            return ""

        maior = max(candidatas, key=_nums)
        if sincronizar and arquivo != maior:
            try:
                _escrever_version(caminho_projeto, maior)
                log.info(
                    _ARQ,
                    "obter_versao_atual",
                    f"VERSION sincronizado para {maior}",
                )
            except OSError as exc:
                log.erro(_ARQ, "obter_versao_atual", str(exc))
        return maior


def obter_proxima_versao(
    caminho_projeto: str,
    *,
    consultar_git: bool = True,
) -> str:
    """Retorna a próxima versão patch; o primeiro salvamento usa v0.1.0."""
    atual = obter_versao_atual(
        caminho_projeto,
        consultar_git=consultar_git,
    )
    return incrementar_versao(atual) if atual else "v0.1.0"


def gravar_versao(caminho_projeto: str, versao: str) -> str:
    """Grava uma versão SemVer no arquivo VERSION e retorna a forma normalizada."""
    normalizada = normalizar_versao(versao)
    if not normalizada:
        raise ValueError(f"Versão SemVer inválida: {versao!r}")
    with _lock:
        _escrever_version(caminho_projeto, normalizada)
    return normalizada


def preparar_versao_commit(caminho_projeto: str) -> tuple[str, str]:
    """Reconcilia VERSION e grava a próxima versão antes do commit."""
    atual = obter_versao_atual(caminho_projeto)
    proxima = incrementar_versao(atual) if atual else "v0.1.0"
    gravar_versao(caminho_projeto, proxima)
    return atual, proxima


def _garantir_version(
    caminho_projeto: str,
    *,
    consultar_git: bool = True,
) -> str:
    """
    Retorna a versão atual do projeto.
    Se VERSION não existir:
      1. Tenta reconciliar VERSION com as tags e commits SemVer.
      2. Cai em 'v0.1.0' como padrão.
      3. Cria o arquivo VERSION com o valor encontrado.
    Deve ser chamado DENTRO de _lock (não adquire o lock novamente).
    """
    versao = obter_versao_atual(
        caminho_projeto,
        consultar_git=consultar_git,
    )
    if versao:
        return versao
    versao = "v0.1.0"

    try:
        _escrever_version(caminho_projeto, versao)
        log.ok(_ARQ, "_garantir_version",
               f"VERSION criado em '{caminho_projeto}': {versao}")
    except Exception as e:
        log.erro(_ARQ, "_garantir_version", f"falha ao criar VERSION: {e}")

    return versao


def _prepend_changelog(caminho_projeto: str, entrada: str) -> None:
    """Insere uma seção no topo do CHANGELOG.md (abaixo do cabeçalho fixo)."""
    arq = os.path.join(caminho_projeto, "CHANGELOG.md")
    try:
        if os.path.exists(arq):
            with open(arq, encoding="utf-8") as arquivo:
                conteudo = arquivo.read()
        else:
            conteudo = "# Histórico do projeto\n\n"

        # Mantém a primeira linha (# Histórico...) no topo, insere logo abaixo
        partes = conteudo.split("\n", 1)
        cabecalho = partes[0]
        resto     = partes[1].lstrip("\n") if len(partes) > 1 else ""
        novo = f"{cabecalho}\n\n{entrada.rstrip()}\n\n{resto}".rstrip() + "\n"

        with open(arq, "w", encoding="utf-8") as f:
            f.write(novo)
    except Exception as e:
        log.erro(_ARQ, "_prepend_changelog", str(e))


# ── API pública ───────────────────────────────────────────────────────

def criar_changelog_inicial(caminho_projeto: str) -> None:
    """
    Cria CHANGELOG.md com cabeçalho vazio.
    Chamado por b__git_ui_conta._ao_publicar_projeto na publicação inicial.
    Idempotente — não faz nada se o arquivo já existir.
    """
    with _lock:
        arq = os.path.join(caminho_projeto, "CHANGELOG.md")
        if os.path.exists(arq):
            return
        try:
            with open(arq, "w", encoding="utf-8") as f:
                f.write("# Histórico do projeto\n\n")
            log.ok(_ARQ, "criar_changelog_inicial",
                   f"CHANGELOG.md criado em {caminho_projeto}")
        except Exception as e:
            log.erro(_ARQ, "criar_changelog_inicial", str(e))


def registrar_changelog_commit(
    caminho_projeto: str, mensagem: str, versao: str
) -> None:
    """
    Registra entrada de commit no CHANGELOG.md.
    VERSION já foi escrito pelo painel Git antes do commit — não reescreve.

    Chamado por c__git_ui_projeto._ao_salvar (dentro de _concluido, após r.ok).
    """
    with _lock:
        try:
            entrada = f"## {versao} — {_data_hoje()}\n- {mensagem}"
            _prepend_changelog(caminho_projeto, entrada)
            log.ok(_ARQ, "registrar_changelog_commit",
                   f"{versao}: {mensagem[:50]}")
        except Exception as e:
            log.erro(_ARQ, "registrar_changelog_commit", str(e))


def registrar_commit(caminho_projeto: str, mensagem: str) -> str:
    """
    Lê VERSION (criando-o se ausente), bumpa patch, escreve VERSION e CHANGELOG.md.
    Uso da IA: o commit já foi feito, o bump vem depois e entra no próximo commit.

    Chamado por ias_handlers._processar_hen_git (código 0, comando commit).
    Retorna a nova versão.
    """
    with _lock:
        versao_atual = obter_versao_atual(
            caminho_projeto,
            consultar_git=False,
        )
        nova_versao = (
            incrementar_versao(versao_atual) if versao_atual else "v0.1.0"
        )
        try:
            gravar_versao(caminho_projeto, nova_versao)
            entrada = f"## {nova_versao} — {_data_hoje()}\n- {mensagem}"
            _prepend_changelog(caminho_projeto, entrada)
            log.ok(
                _ARQ,
                "registrar_commit",
                f"{versao_atual or 'sem versão'} → {nova_versao}: {mensagem[:50]}",
            )
        except Exception as e:
            log.erro(_ARQ, "registrar_commit", str(e))
        return nova_versao


def registrar_push(caminho_projeto: str) -> None:
    """
    Registra entrada de push no CHANGELOG.md.
    Chamado por c__git_ui_projeto._ao_enviar e por ias_handlers após push OK.
    """
    with _lock:
        # Push é registrado em callback de UI; usa VERSION já reconciliado
        # ao abrir o projeto, sem executar Git sincronamente na interface.
        versao = _garantir_version(
            caminho_projeto,
            consultar_git=False,
        )
        try:
            entrada = f"## {versao} — {_data_hoje()}\n- Enviado ao GitHub"
            _prepend_changelog(caminho_projeto, entrada)
            log.ok(_ARQ, "registrar_push", f"push registrado ({versao})")
        except Exception as e:
            log.erro(_ARQ, "registrar_push", str(e))


def checar_regressao_versao(caminho_projeto: str, versao_nova: str) -> bool:
    """
    Retorna True se versao_nova é menor que o VERSION atual (regressão).
    Usado pela UI do Executável para perguntar ao usuário antes de iniciar release.
    """
    versao_atual = obter_versao_atual(
        caminho_projeto,
        consultar_git=False,
    )
    if not versao_atual:
        return False
    try:
        return comparar_versoes(versao_nova, versao_atual) < 0
    except Exception:
        return False


def registrar_release(
    caminho_projeto: str, versao: str, descricao: str = ""
) -> None:
    """
    Sincroniza VERSION com a versão do release e adiciona entrada no CHANGELOG.
    Se versão nova < atual: loga aviso mas prossegue
    (a UI já perguntou ao usuário via checar_regressao_versao + HenPopup.confirmar).

    Chamado por executavel_explorer._proxima_etapa_release quando a fila termina.
    """
    with _lock:
        versao_norm = normalizar_versao(versao)
        if not versao_norm:
            log.erro(
                _ARQ,
                "registrar_release",
                f"versão SemVer inválida: {versao!r}",
            )
            return
        versao_atual = obter_versao_atual(
            caminho_projeto,
            consultar_git=False,
        )

        # Rede de segurança — UI já deve ter perguntado
        sincronizar_arquivo = True
        try:
            if versao_atual and comparar_versoes(versao_norm, versao_atual) < 0:
                sincronizar_arquivo = False
                log.aviso(_ARQ, "registrar_release",
                          f"versão regressiva: {versao_norm} < {versao_atual} "
                          "(VERSION permanece na maior versão)")
        except Exception:
            pass

        try:
            if sincronizar_arquivo:
                gravar_versao(caminho_projeto, versao_norm)
            desc   = descricao.strip() if descricao.strip() else f"Release {versao_norm}."
            entrada = f"## release {versao_norm} — {_data_hoje()}\n{desc}"
            _prepend_changelog(caminho_projeto, entrada)
            log.ok(_ARQ, "registrar_release", f"release {versao_norm} registrado")
        except Exception as e:
            log.erro(_ARQ, "registrar_release", str(e))
