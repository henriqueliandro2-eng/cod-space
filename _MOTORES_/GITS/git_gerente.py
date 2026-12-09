# 📁 _MOTORES_/Git/git_gerente.py

"""
Detecta se Git está instalado, instala automaticamente se não estiver,
e executa todas as operações Git locais via subprocess.
Sem terminal visível para o usuário.
"""
import base64
import csv
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.request
import tempfile
import uuid
from collections import OrderedDict
from urllib.parse import urlsplit
from pathlib import Path
from dataclasses import dataclass, field
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from CONFIGURA_ import LIMITE_ARQUIVO_GIT_GRANDE_BYTES

_HISTORICO_CACHE_MAX = 96
_historico_cache = OrderedDict()
_historico_cache_lock = threading.RLock()


def _obter_cache_historico(hash_commit: str):
    with _historico_cache_lock:
        dados = _historico_cache.get(hash_commit)
        if dados is not None:
            _historico_cache.move_to_end(hash_commit)
        return dados


def _guardar_cache_historico(hash_commit: str, dados) -> None:
    with _historico_cache_lock:
        _historico_cache[hash_commit] = dados
        _historico_cache.move_to_end(hash_commit)
        while len(_historico_cache) > _HISTORICO_CACHE_MAX:
            _historico_cache.popitem(last=False)


def _pastas_acima_do_limite(arquivos: list[dict], limite_bytes: int) -> list[dict]:
    """Soma tamanhos dos arquivos por diretório sem percorrer o disco."""
    tamanhos = {}
    for arquivo in arquivos:
        caminho = str(arquivo.get("caminho", "")).replace("\\", "/").strip("/")
        tamanho = max(0, int(arquivo.get("tamanho_bytes", 0) or 0))
        partes = caminho.split("/")[:-1]
        for indice in range(1, len(partes) + 1):
            pasta = "/".join(partes[:indice])
            tamanhos[pasta] = tamanhos.get(pasta, 0) + tamanho
    return [
        {"caminho": caminho, "tamanho_bytes": tamanho}
        for caminho, tamanho in sorted(
            tamanhos.items(), key=lambda item: item[1], reverse=True
        )
        if tamanho >= limite_bytes
    ]


@dataclass
class ResultadoGit:
    ok: bool
    saida: str
    erro: str
    tipo: str = ""
    arquivos_conflito: list[str] = field(default_factory=list)
    hash_versao: str = ""
    sincronizado: bool = False

    def __bool__(self):
        return self.ok

class GerenciadorGit:
    """
    Executa operações Git locais de forma simples.
    Detecta e instala Git automaticamente se necessário.
    """

    # ------------------------------------------------------------------
    # Detecção e instalação do Git
    # ------------------------------------------------------------------

    @staticmethod
    def git_instalado() -> bool:
        import shutil
        try:
            # tenta pelo PATH normal
            resultado = subprocess.run(
                ["git", "--version"],
                capture_output=True, text=True, timeout=5,
                **opcoes_processo_sem_console(capturar_saida=True),
            )
            if resultado.returncode == 0:

                return True

        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # fallback: caminhos comuns do Git no Windows
        caminhos = [
            r"C:\Program Files\Git\cmd\git.exe",
            r"C:\Program Files (x86)\Git\cmd\git.exe",
            os.path.expanduser(r"~\AppData\Local\Programs\Git\cmd\git.exe"),
        ]

        return any(os.path.exists(c) for c in caminhos)

    @staticmethod
    def versao_git() -> str:
        # BUG-202807-09b: capture_output=True cria reader thread (PIPE) que
        # dispara 0x8001010d no Windows. Usar TemporaryFile elimina o PIPE.
        try:
            with tempfile.TemporaryFile() as _f:
                subprocess.run(
                    ["git", "--version"],
                    **opcoes_processo_sem_console(stdout=_f),
                )
                _f.seek(0)
                return _f.read().decode(errors="ignore").strip()

        except Exception:

            return ""

    @staticmethod
    def instalar_git_windows(callback_progresso=None) -> bool:
        """
        Baixa e instala o Git para Windows silenciosamente.
        callback_progresso(mensagem: str) é chamado durante o processo.
        """
        if callback_progresso:
            callback_progresso("Verificando versão mais recente do Git...")

        # URL do instalador oficial do Git para Windows (64-bit)
        url = "https://github.com/git-for-windows/git/releases/download/v2.45.2.windows.1/Git-2.45.2-64-bit.exe"

        try:
            with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as tmp:
                caminho_instalador = tmp.name

            if callback_progresso:
                callback_progresso("Baixando Git (pode demorar alguns minutos)...")

            urllib.request.urlretrieve(url, caminho_instalador)

            if callback_progresso:
                callback_progresso("Instalando Git silenciosamente...")

            resultado = subprocess.run(
                [caminho_instalador, "/VERYSILENT", "/NORESTART", "/NOCANCEL"],
                capture_output=True, timeout=300,
                **opcoes_processo_sem_console(capturar_saida=True),
            )

            os.unlink(caminho_instalador)

            if resultado.returncode == 0:
                if callback_progresso:
                    callback_progresso("Git instalado com sucesso!")

                return True

            else:
                if callback_progresso:
                    callback_progresso("Falha na instalação do Git.")

                return False

        except Exception as e:
            if callback_progresso:
                callback_progresso(f"Erro: {e}")

            return False

    # ------------------------------------------------------------------
    # Configuração inicial do Git
    # ------------------------------------------------------------------

    @staticmethod
    def configurar_usuario(nome: str, email: str) -> bool:
        try:
            subprocess.run(["git", "config", "--global", "user.name", nome],
                           capture_output=True,
                           **opcoes_processo_sem_console(capturar_saida=True))
            subprocess.run(["git", "config", "--global", "user.email", email],
                           capture_output=True,
                           **opcoes_processo_sem_console(capturar_saida=True))

            return True

        except Exception:

            return False

    # ------------------------------------------------------------------
    # Operações Git locais
    # ------------------------------------------------------------------

    @staticmethod
    def classificar_erro_salvamento(erro: str) -> str:
        """Classifica falhas de status, git add e git commit sem depender do idioma."""
        texto = (erro or "").casefold()
        if "index.lock" in texto:
            return "index_lock"
        if any(marcador in texto for marcador in (
            "detected dubious ownership",
            "dubious ownership",
            "unsafe repository",
            "safe.directory",
            "propriedade duvidosa",
            "propriedade suspeita",
            "diretório não confiável",
        )):
            return "diretorio_nao_confiavel"
        if any(marcador in texto for marcador in (
            "another git process seems to be running",
            "another git process",
            "could not lock",
            "couldn't lock",
            "cannot lock",
            "unable to create lock",
            "lock file",
            "arquivo de trava",
        )) or (
            ".lock" in texto
            and any(marcador in texto for marcador in (
                "already exists",
                "file exists",
                "já existe",
                "arquivo existe",
                "permission denied",
                "acesso negado",
                "cannot create",
                "unable to create",
            ))
        ):
            return "outra_trava"

        grupos = {
            "identidade": (
                "author identity unknown",
                "please tell me who you are",
                "unable to auto-detect email address",
                "unable to auto detect email address",
                "identidade do autor desconhecida",
                "informe quem você é",
            ),
            "conflito": (
                "unmerged files",
                "you have unmerged paths",
                "fix conflicts and then commit",
                "resolve your current index first",
                "needs merge",
                "arquivos não mesclados",
                "resolva os conflitos",
            ),
            "sem_alteracoes": (
                "nothing to commit",
                "no changes added to commit",
                "nada para confirmar",
                "nenhuma alteração adicionada",
            ),
            "hook": (
                "pre-commit",
                "commit-msg",
                "hook declined",
                "hook failed",
                "hook failure",
                "hook exited",
                "hook was rejected",
            ),
            "filtro_arquivo": (
                "clean filter",
                "filter process",
                "external filter",
                "filter failed",
                "git-lfs",
                "lfs filter",
            ),
            "timeout": (
                "timed out",
                "timeout",
                "demorou demais",
                "tempo limite",
            ),
            "pathspec": (
                "pathspec",
                "did not match any files",
                "não corresponde a nenhum arquivo",
            ),
            "submodulo_sem_commit": (
                "does not have a commit checked out",
                "no commit checked out",
                "submodule has no commit",
                "submódulo sem commit",
                "não tem um commit selecionado",
            ),
            "caminho_longo": (
                "filename too long",
                "file name too long",
                "path too long",
                "nome de arquivo muito longo",
                "caminho muito longo",
            ),
            "sem_espaco": (
                "no space left on device",
                "disk full",
                "not enough space",
                "sem espaço no dispositivo",
                "disco cheio",
            ),
            "permissao": (
                "permission denied",
                "access is denied",
                "acesso negado",
                "permissão negada",
            ),
            "configuracao_invalida": (
                "bad config line",
                "invalid config",
                "bad value for",
                "unable to read config file",
                "arquivo de configuração inválido",
            ),
            "indice_corrompido": (
                "index file corrupt",
                "index file smaller than expected",
                "bad index file",
                "unable to update index file",
                "short read while indexing",
                "arquivo de índice corrompido",
            ),
            "objetos_corrompidos": (
                "bad object",
                "corrupt loose object",
                "loose object is corrupt",
                "packfile is corrupt",
                "object file ",
                "unable to read tree",
                "object database",
                "objeto corrompido",
            ),
            "repositorio_invalido": (
                "not a git repository",
                "não é um repositório git",
            ),
        }
        for categoria, marcadores in grupos.items():
            if any(marcador in texto for marcador in marcadores):
                return categoria
        return "desconhecido"

    def obter_configuracao(self, pasta: str, chave: str) -> str:
        """Lê uma configuração efetiva do Git para preencher um diálogo."""
        resultado = self._executar(["config", "--get", chave], pasta)
        return resultado.saida if resultado.ok else ""

    def configurar_identidade_local(
        self, pasta: str, nome: str, email: str
    ) -> ResultadoGit:
        """Define nome/e-mail apenas neste repositório, nunca globalmente."""
        nome = (nome or "").strip()
        email = (email or "").strip()
        if not nome or not email:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Informe um nome e um e-mail para os commits.",
            )

        for chave, valor in (("user.name", nome), ("user.email", email)):
            resultado = self._executar(
                ["config", "--local", chave, valor], pasta
            )
            if not resultado.ok:
                return resultado

        return ResultadoGit(
            ok=True, saida="Identidade definida neste projeto.", erro=""
        )

    def ativar_caminhos_longos_local(self, pasta: str) -> ResultadoGit:
        """Ativa suporte a caminhos longos somente para este repositório."""
        return self._executar(
            ["config", "--local", "core.longpaths", "true"], pasta
        )

    def adicionar_diretorio_seguro_global(self, pasta: str) -> ResultadoGit:
        """Autoriza explicitamente um caminho exato na lista global do Git."""
        caminho = str(Path(pasta).resolve())
        return self._executar(
            ["config", "--global", "--add", "safe.directory", caminho], pasta
        )

    def arquivos_ignorados(self, pasta: str) -> ResultadoGit:
        """Lista arquivos não rastreados que o Git ignora por configuração."""
        resultado = self._executar(
            ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"],
            pasta,
        )
        if not resultado.ok:
            return resultado
        caminhos = [item for item in resultado.saida.split("\0") if item]
        return ResultadoGit(
            ok=True, saida="\n".join(caminhos), erro=""
        )

    def _arquivo_ignore_global(self, caminho_arquivo: str | None = None):
        if caminho_arquivo:
            return str(Path(caminho_arquivo).resolve()), ""
        try:
            from .git_ignore_global import ignore_global_git

            return ignore_global_git().arquivo_para_git(self._cmd_git())
        except Exception as exc:
            return "", f"Não consegui carregar o Ignore Global da IDE: {exc}"

    @staticmethod
    def _args_com_ignore_global(args: list[str], caminho_arquivo: str):
        return [
            "-c",
            f"core.excludesFile={caminho_arquivo}",
            *args,
        ]

    def limpar_cache_ignore_global(
        self,
        pasta: str,
        caminho_arquivo: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """Desrastreia arquivos bloqueados pelas regras globais da IDE.

        A lista vem do Git, não de uma expansão manual de curingas. Os
        arquivos físicos permanecem intactos.
        """
        caminho_arquivo, erro = self._arquivo_ignore_global(caminho_arquivo)
        if not caminho_arquivo:
            return ResultadoGit(ok=False, saida="", erro=erro)
        r = self._executar(
            self._args_com_ignore_global(
                ["ls-files", "-c", "-i", f"--exclude-from={caminho_arquivo}", "-z"],
                caminho_arquivo,
            ),
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not r.ok:
            return ResultadoGit(ok=False, saida="", erro=r.erro)
        arquivos = [item for item in r.saida.split("\0") if item]
        return self._remover_arquivos_do_indice(
            pasta, arquivos, cancel_event=cancel_event
        )

    def _remover_arquivos_do_indice(
        self, pasta: str, arquivos: list[str], cancel_event=None
    ) -> ResultadoGit:
        if not arquivos:
            return ResultadoGit(ok=True, saida="", erro="")

        # O stdin evita passar milhares de caminhos pelo CreateProcess do
        # Windows, cujo limite de linha de comando é 32.767 caracteres.
        pathspecs = [f":(literal){caminho}" for caminho in arquivos]
        resultado = self._executar(
            [
                "rm",
                "-r",
                "--cached",
                "-f",
                "--ignore-unmatch",
                "--pathspec-from-file=-",
                "--pathspec-file-nul",
            ],
            pasta,
            cancel_event=cancel_event,
            input_data="\0".join(pathspecs) + "\0",
        )
        if not resultado.ok and self._suporta_pathspec_por_stdin(erro=resultado.erro):
            resultado = self._remover_arquivos_do_indice_em_lotes(
                pasta,
                pathspecs,
                cancel_event=cancel_event,
            )
        if not resultado.ok:
            return resultado
        return ResultadoGit(
            ok=True,
            saida="\n".join(arquivos),
            erro="",
        )

    @staticmethod
    def _suporta_pathspec_por_stdin(erro: str) -> bool:
        """Indica que o Git instalado não reconhece os switches de stdin."""
        texto = (erro or "").casefold()
        return (
            "pathspec-from-file" in texto
            and any(marcador in texto for marcador in (
                "unknown option",
                "unknown switch",
                "unrecognized option",
                "opção desconhecida",
            ))
        )

    def _remover_arquivos_do_indice_em_lotes(
        self,
        pasta: str,
        pathspecs: list[str],
        cancel_event=None,
        limite_caracteres: int = 3000,
    ) -> ResultadoGit:
        """Fallback para Git antigo; mantém cada chamada bem abaixo do limite."""
        lote = []
        tamanho_lote = 0
        for pathspec in pathspecs:
            tamanho = len(pathspec) + 3  # espaço e aspas de proteção.
            if tamanho > limite_caracteres:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        "O Git instalado não aceita pathspecs por stdin e este "
                        "caminho é longo demais para a alternativa em lotes."
                    ),
                )
            if lote and tamanho_lote + tamanho > limite_caracteres:
                resultado = self._executar(
                    [
                        "rm", "-r", "--cached", "-f", "--ignore-unmatch",
                        "--", *lote,
                    ],
                    pasta,
                    cancel_event=cancel_event,
                )
                if not resultado.ok:
                    return resultado
                lote = []
                tamanho_lote = 0
            lote.append(pathspec)
            tamanho_lote += tamanho

        if lote:
            return self._executar(
                [
                    "rm", "-r", "--cached", "-f", "--ignore-unmatch",
                    "--", *lote,
                ],
                pasta,
                cancel_event=cancel_event,
            )
        return ResultadoGit(ok=True, saida="", erro="")

    def _consultar_regras_ignoradas(
        self,
        pasta: str,
        caminhos: list[str],
        arquivo_ignore_global: str,
        cancel_event=None,
    ) -> tuple[dict[str, dict], ResultadoGit]:
        """Retorna o padrão e a origem da regra que ignora cada caminho."""
        caminhos = list(dict.fromkeys(caminho for caminho in caminhos if caminho))
        if not caminhos:
            return {}, ResultadoGit(ok=True, saida="", erro="")
        resultado = self._executar(
            self._args_com_ignore_global(
                ["check-ignore", "--no-index", "-v", "-z", "--stdin"],
                arquivo_ignore_global,
            ),
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
            input_data="\0".join(caminhos) + "\0",
        )
        # O Git retorna código 1 quando nenhum caminho corresponde a uma regra.
        if not resultado.ok and resultado.erro:
            return {}, resultado

        campos = [campo for campo in resultado.saida.split("\0") if campo]
        ignorados = {}
        for indice in range(0, len(campos) - 3, 4):
            origem, linha, padrao, caminho = campos[indice:indice + 4]
            origem_global = False
            try:
                origem_global = os.path.normcase(
                    str(Path(origem).expanduser().resolve())
                ) == os.path.normcase(
                    str(Path(arquivo_ignore_global).expanduser().resolve())
                )
            except OSError:
                origem_global = os.path.normcase(origem) == os.path.normcase(
                    arquivo_ignore_global
                )
            ignorados[caminho] = {
                "origem": "Ignore Global" if origem_global else ".gitignore",
                "arquivo_regra": origem,
                "linha_regra": linha,
                "regra_global": padrao if origem_global else "",
            }
        return ignorados, ResultadoGit(ok=True, saida="", erro="")

    def arquivos_pesados(
        self,
        pasta: str,
        caminho_arquivo_ignore: str | None = None,
        limite_bytes: int = LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
        cancel_event=None,
    ) -> tuple[list[dict], ResultadoGit]:
        """Lista arquivos no índice/working tree acima do limite configurado."""
        ignore_file, erro = self._arquivo_ignore_global(caminho_arquivo_ignore)
        if not ignore_file:
            return [], ResultadoGit(ok=False, saida="", erro=erro)

        r = self._executar(
            self._args_com_ignore_global(
                ["ls-files", "-c", "-o", "--exclude-standard", "-z"],
                ignore_file,
            ),
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not r.ok:
            return [], r

        pesados = []
        raiz = Path(pasta)
        for relativo in (item for item in r.saida.split("\0") if item):
            try:
                caminho = raiz / relativo
                info = caminho.lstat()
                if not caminho.is_symlink() and info.st_size >= limite_bytes:
                    pesados.append({
                        "caminho": relativo,
                        "tamanho_bytes": info.st_size,
                    })
            except OSError:
                continue
        pesados.sort(key=lambda item: item["tamanho_bytes"], reverse=True)
        return pesados, ResultadoGit(ok=True, saida="", erro="")

    def arquivos_bloqueados(
        self,
        pasta: str,
        caminho_arquivo_ignore: str | None = None,
        limite_bytes: int = LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
        cancel_event=None,
    ) -> dict:
        """Lista arquivos e pastas bloqueados no índice ou em commits pendentes."""
        ignore_file, erro = self._arquivo_ignore_global(caminho_arquivo_ignore)
        if not ignore_file:
            return {"ok": False, "erro": erro, "arquivos": []}

        r_index = self._executar(
            ["ls-files", "--stage", "-z"],
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not r_index.ok:
            return {"ok": False, "erro": r_index.erro, "arquivos": []}

        blobs_por_caminho = {}
        objetos = set()
        for registro in (item for item in r_index.saida.split("\0") if item):
            metadados, separador, caminho = registro.partition("\t")
            partes = metadados.split()
            if not separador or len(partes) < 3 or not caminho:
                continue
            oid = partes[1]
            objetos.add(oid)
            atual = blobs_por_caminho.get(caminho)
            # Em conflito, o índice pode ter três estágios para o mesmo caminho.
            if atual is None or partes[2] == "0":
                blobs_por_caminho[caminho] = oid

        tamanhos_objetos = {}
        if objetos:
            entrada = "\n".join(sorted(objetos)) + "\n"
            r_tamanhos = self._executar(
                ["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
                pasta,
                preservar_saida=True,
                cancel_event=cancel_event,
                input_data=entrada,
            )
            if not r_tamanhos.ok:
                return {"ok": False, "erro": r_tamanhos.erro, "arquivos": []}
            for linha in r_tamanhos.saida.splitlines():
                partes = linha.split()
                if len(partes) != 3 or partes[1] != "blob":
                    continue
                try:
                    tamanhos_objetos[partes[0]] = int(partes[2])
                except ValueError:
                    continue

        caminhos_indice = list(blobs_por_caminho)
        ignorados, resultado_ignore = self._consultar_regras_ignoradas(
            pasta,
            caminhos_indice,
            ignore_file,
            cancel_event=cancel_event,
        )
        if not resultado_ignore.ok:
            return {
                "ok": False,
                "erro": resultado_ignore.erro,
                "arquivos": [],
            }

        raiz = Path(pasta)
        arquivos = {}

        def _obter(caminho):
            caminho = str(caminho or "").replace("\\", "/").strip("/")
            if not caminho:
                return None
            return arquivos.setdefault(
                caminho,
                {
                    "caminho": caminho,
                    "tamanho_bytes": 0,
                    "motivos": [],
                    "no_indice": False,
                    "eh_pasta": False,
                    "commits_pendentes": [],
                    "purgavel": False,
                    "regra_global": "",
                    "bloqueado_global": False,
                },
            )

        def _adicionar_motivo(item, motivo):
            if motivo and motivo not in item["motivos"]:
                item["motivos"].append(motivo)

        tamanhos_indice = []
        for caminho, oid in blobs_por_caminho.items():
            arquivo = raiz / caminho
            tamanho = tamanhos_objetos.get(oid, 0)
            try:
                tamanho = arquivo.lstat().st_size
            except OSError:
                pass
            tamanhos_indice.append(
                {"caminho": caminho, "tamanho_bytes": tamanho}
            )

            detalhe_ignore = ignorados.get(caminho, {})
            motivos = []
            if detalhe_ignore:
                motivos.append(detalhe_ignore["origem"])
            if tamanho >= limite_bytes:
                motivos.append("> 100 MB")
            if not motivos:
                continue

            item = _obter(caminho)
            item["tamanho_bytes"] = tamanho
            item["no_indice"] = True
            item["regra_global"] = detalhe_ignore.get("regra_global", "")
            item["bloqueado_global"] = detalhe_ignore.get("origem") == "Ignore Global"
            for motivo in motivos:
                _adicionar_motivo(item, motivo)
            partes = caminho.split("/")[:-1]
            for indice in range(1, len(partes) + 1):
                pasta_relativa = "/".join(partes[:indice])
                pai = _obter(pasta_relativa)
                pai["no_indice"] = True
                pai["eh_pasta"] = True
                pai["tamanho_bytes"] += tamanho
                if detalhe_ignore:
                    _adicionar_motivo(pai, detalhe_ignore["origem"])
                    pai["regra_global"] = (
                        pai["regra_global"] or detalhe_ignore.get("regra_global", "")
                    )

        for diretorio in _pastas_acima_do_limite(tamanhos_indice, limite_bytes):
            item = _obter(diretorio["caminho"])
            item["no_indice"] = True
            item["eh_pasta"] = True
            item["tamanho_bytes"] = max(
                item["tamanho_bytes"], diretorio["tamanho_bytes"]
            )
            _adicionar_motivo(item, "> 100 MB")

        analise = self.commits_pendentes(
            pasta,
            caminho_arquivo_ignore=ignore_file,
            limite_bytes=limite_bytes,
            cancel_event=cancel_event,
        )
        if not analise.get("ok"):
            erro_sem_remoto = "ainda não tem repositório remoto configurado"
            if erro_sem_remoto not in str(analise.get("erro", "")).casefold():
                return {
                    "ok": False,
                    "erro": analise.get("erro") or "Falha ao analisar commits pendentes.",
                    "arquivos": [],
                }
            commits = []
        else:
            commits = analise.get("commits", [])

        for commit in commits:
            rotulo = commit.get("versao") or commit.get("hash_curto") or "sem versão"
            detalhe_commit = {
                "hash_completo": commit.get("hash_completo", ""),
                "hash_curto": commit.get("hash_curto", ""),
                "versao": commit.get("versao", ""),
                "rotulo": rotulo,
            }
            itens_pendentes = [
                *commit.get("arquivos_bloqueados", []),
                *commit.get("pastas_pesadas", []),
            ]
            for bloqueado in itens_pendentes:
                caminho = str(bloqueado.get("caminho", "")).replace("\\", "/").strip("/")
                if not caminho:
                    continue
                item = _obter(caminho)
                if bloqueado in commit.get("pastas_pesadas", []):
                    item["eh_pasta"] = True
                item["tamanho_bytes"] = max(
                    item["tamanho_bytes"],
                    int(bloqueado.get("tamanho_bytes", 0) or 0),
                )
                for motivo in bloqueado.get("motivos", []):
                    _adicionar_motivo(item, motivo)
                if not bloqueado.get("motivos"):
                    _adicionar_motivo(item, "> 100 MB")
                _adicionar_motivo(item, f"Preso no commit {rotulo}")
                if detalhe_commit not in item["commits_pendentes"]:
                    detalhe_commit["purgavel"] = bool(
                        analise.get("upstream")
                    )
                    item["commits_pendentes"].append(detalhe_commit)
                item["purgavel"] = item["purgavel"] or bool(
                    analise.get("upstream")
                )
                if bloqueado.get("regra_global"):
                    item["regra_global"] = bloqueado["regra_global"]
                    item["bloqueado_global"] = True
                prefixo_pasta = caminho.rstrip("/") + "/"
                if caminho in blobs_por_caminho or any(
                    atual.startswith(prefixo_pasta)
                    for atual in blobs_por_caminho
                ):
                    item["no_indice"] = True

        saida = sorted(
            arquivos.values(),
            key=lambda item: (
                not bool(item["commits_pendentes"]),
                -int(item["tamanho_bytes"]),
                item["caminho"].casefold(),
            ),
        )
        return {"ok": True, "erro": "", "arquivos": saida}

    def remover_do_indice(self, pasta: str, caminho: str, cancel_event=None):
        """Remove arquivo/pasta do índice por stdin, mantendo o conteúdo no disco."""
        caminho = str(caminho or "").replace("\\", "/").strip("/")
        if not caminho or "\0" in caminho:
            return ResultadoGit(ok=False, saida="", erro="Caminho inválido.")
        r_index = self._executar(
            ["ls-files", "-z"],
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not r_index.ok:
            return r_index
        prefixo = caminho.rstrip("/") + "/"
        selecionados = [
            item
            for item in r_index.saida.split("\0")
            if item == caminho or item.startswith(prefixo)
        ]
        return self._remover_arquivos_do_indice(
            pasta, selecionados, cancel_event=cancel_event
        )

    def purgar_commit_pendente(
        self,
        pasta: str,
        caminho: str,
        caminho_arquivo_ignore: str | None = None,
        limite_bytes: int = LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
        cancel_event=None,
    ) -> ResultadoGit:
        """Consolida commits locais no upstream e desrastreia o caminho escolhido."""
        caminho = str(caminho or "").replace("\\", "/").strip("/")
        if not caminho or "\0" in caminho:
            return ResultadoGit(ok=False, saida="", erro="Caminho inválido.")
        analise = self.commits_pendentes(
            pasta,
            caminho_arquivo_ignore=caminho_arquivo_ignore,
            limite_bytes=limite_bytes,
            cancel_event=cancel_event,
        )
        if not analise.get("ok"):
            return ResultadoGit(
                ok=False,
                saida="",
                erro=analise.get("erro") or "Não consegui consultar os commits pendentes.",
            )

        prefixo = caminho.rstrip("/") + "/"

        def _corresponde(candidato):
            candidato = str(candidato or "").replace("\\", "/").strip("/")
            return candidato == caminho or candidato.startswith(prefixo)

        commits_com_caminho = []
        for commit in analise.get("commits", []):
            itens = [
                *commit.get("arquivos_bloqueados", []),
                *commit.get("pastas_pesadas", []),
            ]
            if any(_corresponde(item.get("caminho")) for item in itens):
                commits_com_caminho.append(commit)
        if not commits_com_caminho:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="O caminho não está bloqueado em commits locais pendentes.",
            )

        referencia = str(analise.get("upstream", "")).strip()
        if not referencia:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Não há base remota confirmada para purgar os commits pendentes.",
            )
        r_base = self._executar(
            ["rev-parse", "--verify", f"{referencia}^{{commit}}"],
            pasta,
            cancel_event=cancel_event,
        )
        if not r_base.ok or not r_base.saida.strip():
            return ResultadoGit(
                ok=False,
                saida="",
                erro=f"Não consegui confirmar a base remota {referencia}: {r_base.erro}",
            )

        r_reset = self._executar(
            ["reset", "--soft", r_base.saida.strip()],
            pasta,
            cancel_event=cancel_event,
        )
        if not r_reset.ok:
            return r_reset
        r_rm = self.remover_do_indice(
            pasta,
            caminho,
            cancel_event=cancel_event,
        )
        if not r_rm.ok:
            return ResultadoGit(
                ok=False,
                saida="Os commits locais foram consolidados; o arquivo continua no disco.",
                erro=(
                    "O histórico local foi consolidado, mas não consegui remover "
                    f"o caminho do índice Git: {r_rm.erro}"
                ),
            )
        return ResultadoGit(
            ok=True,
            saida=(
                f"{len(commits_com_caminho)} commit(s) local(is) consolidado(s); "
                "o caminho foi removido do índice e mantido no disco."
            ),
            erro="",
        )

    def limpar_historico_bloqueado(
        self,
        pasta: str,
        caminhos: list[str],
        caminho_arquivo_ignore: str | None = None,
        limite_bytes: int = LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
        cancel_event=None,
    ) -> ResultadoGit:
        """Remove arquivos bloqueados dos commits locais sem apagar arquivos.

        Com uma base remota local confirmada, move HEAD com reset --soft e
        desrastreia os caminhos bloqueados. Sem essa base, cria um novo commit
        raiz usando um índice temporário, preservando os arquivos no diretório.
        """
        solicitados = []
        for valor in caminhos or []:
            caminho = str(valor or "").replace("\\", "/").strip("/")
            if (
                not caminho
                or "\0" in caminho
                or caminho.startswith("/")
                or re.match(r"^[A-Za-z]:", caminho)
                or any(parte == ".." for parte in caminho.split("/"))
            ):
                return ResultadoGit(
                    ok=False, saida="", erro="Um dos caminhos bloqueados é inválido."
                )
            if caminho not in solicitados:
                solicitados.append(caminho)
        if not solicitados:
            return ResultadoGit(
                ok=False, saida="", erro="Não há caminhos bloqueados para limpar."
            )

        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)
        analise = self.commits_pendentes(
            pasta,
            caminho_arquivo_ignore=ignore_file,
            limite_bytes=limite_bytes,
            cancel_event=cancel_event,
        )
        if not analise.get("ok"):
            return ResultadoGit(
                ok=False,
                saida="",
                erro=analise.get("erro") or "Não consegui consultar o histórico local.",
            )

        bloqueados = set()
        for commit in analise.get("commits", []):
            for item in (
                *commit.get("arquivos_bloqueados", []),
                *commit.get("arquivos_pesados", []),
                *commit.get("pastas_pesadas", []),
            ):
                caminho = str(item.get("caminho", "")).replace("\\", "/").strip("/")
                if caminho:
                    bloqueados.add(caminho)
            for caminho in commit.get("arquivos_ignorados", []):
                caminho = str(caminho or "").replace("\\", "/").strip("/")
                if caminho:
                    bloqueados.add(caminho)

        if any(caminho not in bloqueados for caminho in solicitados):
            return ResultadoGit(
                ok=False,
                saida="",
                erro="A lista inclui um caminho que não está bloqueado no histórico pendente.",
            )

        referencia = str(analise.get("upstream", "")).strip()
        if referencia:
            r_base = self._executar(
                ["rev-parse", "--verify", f"{referencia}^{{commit}}"],
                pasta,
                cancel_event=cancel_event,
            )
            if not r_base.ok or not r_base.saida:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=f"Não consegui confirmar a base remota {referencia}: {r_base.erro}",
                )
            return self._limpar_bloqueados_com_base(
                pasta,
                solicitados,
                r_base.saida.strip(),
                cancel_event=cancel_event,
            )

        return self._reconstruir_historico_inicial_sem_bloqueios(
            pasta,
            solicitados,
            ignore_file,
            cancel_event=cancel_event,
        )

    def _limpar_bloqueados_com_base(
        self,
        pasta: str,
        caminhos: list[str],
        hash_base: str,
        cancel_event=None,
    ) -> ResultadoGit:
        r_head = self._executar(["rev-parse", "--verify", "HEAD"], pasta)
        if not r_head.ok or not r_head.saida:
            return ResultadoGit(
                ok=False, saida="", erro="Não consegui confirmar o histórico local atual."
            )
        hash_anterior = r_head.saida.strip()
        r_index = self._executar(["rev-parse", "--git-path", "index"], pasta)
        if not r_index.ok or not r_index.saida:
            return ResultadoGit(
                ok=False, saida="", erro="Não consegui localizar o índice Git atual."
            )
        index_path = Path(r_index.saida.strip())
        if not index_path.is_absolute():
            index_path = Path(pasta) / index_path
        try:
            index_original = index_path.read_bytes() if index_path.exists() else None
        except OSError as exc:
            return ResultadoGit(
                ok=False, saida="", erro=f"Não consegui guardar o índice Git: {exc}"
            )

        r_reset = self._executar(
            ["reset", "--soft", hash_base],
            pasta,
            cancel_event=cancel_event,
        )
        if not r_reset.ok:
            return r_reset

        r_index_atual = self._executar(
            ["ls-files", "-z"],
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not r_index_atual.ok:
            r_remocao = r_index_atual
        else:
            selecionados = [
                atual
                for atual in r_index_atual.saida.split("\0")
                if atual
                and any(
                    atual == caminho or atual.startswith(caminho.rstrip("/") + "/")
                    for caminho in caminhos
                )
            ]
            r_remocao = self._remover_arquivos_do_indice(
                pasta,
                selecionados,
                cancel_event=cancel_event,
            )
        if not r_remocao.ok:
            r_retorno = self._executar(
                ["reset", "--soft", hash_anterior],
                pasta,
            )
            erro_indice = ""
            if index_original is not None:
                try:
                    index_path.parent.mkdir(parents=True, exist_ok=True)
                    temporario = index_path.with_name(index_path.name + ".hen-tmp")
                    temporario.write_bytes(index_original)
                    os.replace(temporario, index_path)
                except OSError as exc:
                    erro_indice = f" Não consegui restaurar o índice original: {exc}"
            if not r_retorno.ok:
                erro_indice += (
                    " Não consegui restaurar o ponteiro HEAD anterior: "
                    f"{r_retorno.erro}"
                )
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Não consegui remover os caminhos bloqueados do índice."
                    f"{erro_indice} Detalhe: {r_remocao.erro}"
                ),
            )

        return ResultadoGit(
            ok=True,
            saida=(
                "Os commits locais foram consolidados na base remota; os caminhos "
                "bloqueados saíram do índice e os arquivos continuam no disco."
            ),
            erro="",
        )

    def _reconstruir_historico_inicial_sem_bloqueios(
        self,
        pasta: str,
        caminhos_bloqueados: list[str],
        caminho_arquivo_ignore: str,
        cancel_event=None,
    ) -> ResultadoGit:
        raiz = Path(pasta).resolve()
        r_head = self._executar(["rev-parse", "--verify", "HEAD"], str(raiz))
        if not r_head.ok or not r_head.saida:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Não consegui confirmar o commit local que será substituído.",
            )
        hash_anterior = r_head.saida.strip()
        r_branch = self._executar(
            ["symbolic-ref", "--quiet", "--short", "HEAD"],
            str(raiz),
        )
        branch = r_branch.saida.strip() if r_branch.ok else ""
        if not branch:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="A limpeza sem base remota exige uma ramificação local ativa.",
            )
        r_validar_branch = self._executar(
            ["check-ref-format", "--branch", branch],
            str(raiz),
        )
        if not r_validar_branch.ok:
            return ResultadoGit(
                ok=False, saida="", erro="O nome da ramificação local é inválido."
            )

        r_git_dir = self._executar(
            ["rev-parse", "--absolute-git-dir"],
            str(raiz),
        )
        if not r_git_dir.ok or not r_git_dir.saida:
            return ResultadoGit(
                ok=False, saida="", erro="Não consegui localizar os dados do Git."
            )
        git_dir = Path(r_git_dir.saida.strip())
        try:
            fd, index_temporario = tempfile.mkstemp(
                prefix="hen-index-clean-",
                dir=str(git_dir),
            )
            os.close(fd)
            os.unlink(index_temporario)
        except OSError as exc:
            return ResultadoGit(
                ok=False, saida="", erro=f"Não consegui preparar a limpeza segura: {exc}"
            )

        env_index = {"GIT_INDEX_FILE": index_temporario}
        try:
            r_vazio = self._executar(
                ["read-tree", "--empty"],
                str(raiz),
                env=env_index,
                cancel_event=cancel_event,
            )
            if not r_vazio.ok:
                return r_vazio

            r_arquivos = self._executar(
                self._args_com_ignore_global(
                    ["ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                    caminho_arquivo_ignore,
                ),
                str(raiz),
                preservar_saida=True,
                cancel_event=cancel_event,
            )
            if not r_arquivos.ok:
                return r_arquivos

            candidatos = []
            for caminho in r_arquivos.saida.split("\0"):
                if not caminho:
                    continue
                if any(
                    caminho == bloqueado
                    or caminho.startswith(bloqueado.rstrip("/") + "/")
                    for bloqueado in caminhos_bloqueados
                ):
                    continue
                candidatos.append(f":(literal){caminho}")

            if candidatos:
                r_add = self._executar(
                    [
                        "add",
                        "-f",
                        "-A",
                        "--pathspec-from-file=-",
                        "--pathspec-file-nul",
                    ],
                    str(raiz),
                    env=env_index,
                    cancel_event=cancel_event,
                    input_data="\0".join(candidatos) + "\0",
                )
                if not r_add.ok:
                    return r_add

            r_tree = self._executar(
                ["write-tree"],
                str(raiz),
                env=env_index,
                cancel_event=cancel_event,
            )
            if not r_tree.ok or not r_tree.saida:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=r_tree.erro or "Não consegui montar a nova versão inicial.",
                )

            r_commit = self._executar(
                ["commit-tree", r_tree.saida.strip(), "-m",
                 "Histórico limpo para remover arquivos bloqueados"],
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_commit.ok or not r_commit.saida:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=r_commit.erro or "Não consegui criar o novo commit inicial.",
                )

            hash_novo = r_commit.saida.strip()
            referencia = f"refs/heads/{branch}"
            r_atualizar_ref = self._executar(
                ["update-ref", referencia, hash_novo, hash_anterior],
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_atualizar_ref.ok:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        "O histórico mudou durante a limpeza; não alterei a "
                        f"ramificação. Detalhe: {r_atualizar_ref.erro}"
                    ),
                )

            r_reset = self._executar(
                ["reset", "--mixed", hash_novo],
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_reset.ok:
                r_restaurar_ref = self._executar(
                    ["update-ref", referencia, hash_anterior, hash_novo],
                    str(raiz),
                )
                complemento = (
                    ""
                    if r_restaurar_ref.ok
                    else f" A ramificação nova não foi revertida: {r_restaurar_ref.erro}"
                )
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=f"Não consegui atualizar o índice Git: {r_reset.erro}{complemento}",
                )
        finally:
            try:
                os.unlink(index_temporario)
            except OSError:
                pass

        return ResultadoGit(
            ok=True,
            saida=(
                "O histórico local agora começa em um commit limpo; os caminhos "
                "bloqueados não foram incluídos e nenhum arquivo do projeto foi apagado."
            ),
            erro="",
        )

    def commits_pendentes(
        self,
        pasta: str,
        caminho_arquivo_ignore: str | None = None,
        limite_bytes: int = LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
        cancel_event=None,
    ) -> dict:
        """Lista commits não enviados e estima o tamanho dos blobs novos.

        A estimativa soma os blobs únicos que cada commit acrescenta ao
        histórico remoto; não equivale ao tamanho comprimido da transferência.
        """
        if not self.eh_repositorio_git(pasta):
            return {
                "ok": True,
                "erro": "",
                "branch": "",
                "upstream": "",
                "commits": [],
                "tamanho_total_bytes": 0,
                "arquivos_pesados": [],
                "arquivos_ignorados": [],
            }
        if not self.tem_commit(pasta):
            return {
                "ok": True,
                "erro": "",
                "branch": self.branch_atual(pasta),
                "upstream": "",
                "commits": [],
                "tamanho_total_bytes": 0,
                "arquivos_pesados": [],
                "arquivos_ignorados": [],
            }

        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return {"ok": False, "erro": erro_ignore, "commits": []}

        upstream = self._executar(
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
            pasta,
            cancel_event=cancel_event,
        )
        branch = self.branch_atual(pasta)
        if upstream.ok:
            referencia = upstream.saida.strip()
            intervalo = f"{referencia}..HEAD"
        else:
            remoto_local = self._executar(
                ["show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}"],
                pasta,
                cancel_event=cancel_event,
            )
            if remoto_local.ok:
                referencia = f"origin/{branch}"
                intervalo = f"{referencia}..HEAD"
            else:
                remoto_url = self._executar(
                    ["remote", "get-url", "origin"], pasta,
                    cancel_event=cancel_event,
                )
                if not remoto_url.ok:
                    return {
                        "ok": False,
                        "erro": "Este projeto ainda não tem repositório remoto configurado.",
                        "commits": [],
                    }
                referencia = ""
                intervalo = "HEAD"

        formato = "%H%x1f%h%x1f%ct%x1f%s"
        r_log = self._executar(
            ["log", f"--format={formato}", "--reverse", intervalo],
            pasta,
            cancel_event=cancel_event,
        )
        if not r_log.ok:
            return {"ok": False, "erro": r_log.erro, "commits": []}

        commits = []
        for linha in r_log.saida.splitlines():
            partes = linha.split("\x1f", 3)
            if len(partes) != 4:
                continue
            hash_completo, hash_curto, timestamp, mensagem = partes
            try:
                quando = time.strftime(
                    "%d/%m/%Y %H:%M", time.localtime(int(timestamp))
                )
            except (TypeError, ValueError, OverflowError):
                quando = ""
            commits.append({
                "hash_completo": hash_completo,
                "hash_curto": hash_curto,
                "timestamp": timestamp,
                "quando": quando,
                "mensagem": mensagem,
                "versao": "",
                "tamanho_bytes": 0,
                "arquivos_pesados": [],
                "pastas_pesadas": [],
                "arquivos_ignorados": [],
                "arquivos_bloqueados": [],
                "_objetos": set(),
            })

        if not commits:
            return {
                "ok": True,
                "erro": "",
                "branch": branch,
                "upstream": referencia,
                "commits": [],
                "tamanho_total_bytes": 0,
                "arquivos_pesados": [],
                "arquivos_ignorados": [],
            }

        todos_objetos = set()
        for commit in commits:
            hash_commit = commit["hash_completo"]
            r_objetos = self._executar(
                ["rev-list", "--objects", f"{hash_commit}^..{hash_commit}"],
                pasta,
                preservar_saida=True,
                cancel_event=cancel_event,
            )
            if not r_objetos.ok:
                r_objetos = self._executar(
                    ["rev-list", "--objects", hash_commit],
                    pasta,
                    preservar_saida=True,
                    cancel_event=cancel_event,
                )
            if not r_objetos.ok:
                return {"ok": False, "erro": r_objetos.erro, "commits": []}
            caminhos_objeto = {}
            for item in r_objetos.saida.splitlines():
                oid, separador, caminho = item.partition(" ")
                if not oid:
                    continue
                commit["_objetos"].add(oid)
                todos_objetos.add(oid)
                if separador and caminho:
                    caminhos_objeto.setdefault(oid, set()).add(caminho)
            commit["_caminhos_objeto"] = caminhos_objeto

            r_version = self._executar(
                ["show", f"{hash_commit}:VERSION"],
                pasta,
                cancel_event=cancel_event,
            )
            if r_version.ok:
                commit["versao"] = r_version.saida.strip()
            else:
                import re

                match = re.match(
                    r"^\s*(v?\d+\.\d+\.\d+)\b",
                    commit["mensagem"],
                    re.IGNORECASE,
                )
                if match:
                    commit["versao"] = match.group(1)

        entrada_objetos = "\n".join(sorted(todos_objetos))
        if entrada_objetos:
            entrada_objetos += "\n"
        r_tamanhos = self._executar(
            ["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
            input_data=entrada_objetos,
        )
        if not r_tamanhos.ok:
            return {"ok": False, "erro": r_tamanhos.erro, "commits": []}

        tamanhos = {}
        tipos = {}
        for linha in r_tamanhos.saida.splitlines():
            partes = linha.split()
            if len(partes) != 3:
                continue
            try:
                oid, tipo, tamanho = partes[0], partes[1], int(partes[2])
            except ValueError:
                continue
            tamanhos[oid] = tamanho
            tipos[oid] = tipo

        caminhos_blob = sorted({
            caminho
            for commit in commits
            for oid, caminhos in commit.get("_caminhos_objeto", {}).items()
            if tipos.get(oid) == "blob"
            for caminho in caminhos
        })
        ignorados_detalhes = {}
        if caminhos_blob:
            ignorados_detalhes, r_ignorados = self._consultar_regras_ignoradas(
                pasta,
                caminhos_blob,
                ignore_file,
                cancel_event=cancel_event,
            )
            if not r_ignorados.ok:
                return {"ok": False, "erro": r_ignorados.erro, "commits": []}
        ignorados = set(ignorados_detalhes)

        objetos_totais = set()
        caminhos_pesados = {}
        for commit in commits:
            blobs_commit = {
                oid for oid in commit["_objetos"]
                if tipos.get(oid) == "blob"
            }
            arquivos_blob_commit = []
            commit["tamanho_bytes"] = sum(
                tamanhos.get(oid, 0) for oid in blobs_commit
            )
            objetos_totais.update(blobs_commit)
            for oid in blobs_commit:
                tamanho = tamanhos.get(oid, 0)
                for caminho in commit.get("_caminhos_objeto", {}).get(oid, set()):
                    arquivos_blob_commit.append({
                        "caminho": caminho,
                        "tamanho_bytes": tamanho,
                    })
                    motivos = []
                    regra_ignorada = ignorados_detalhes.get(caminho, {})
                    if regra_ignorada:
                        motivos.append(regra_ignorada["origem"])
                    if tamanho >= limite_bytes:
                        motivos.append("> 100 MB")
                    if motivos:
                        commit["arquivos_bloqueados"].append({
                            "caminho": caminho,
                            "tamanho_bytes": tamanho,
                            "motivos": motivos,
                            "regra_global": regra_ignorada.get("regra_global", ""),
                        })
                    if tamanho >= limite_bytes:
                        commit["arquivos_pesados"].append({
                            "caminho": caminho,
                            "tamanho_bytes": tamanho,
                        })
                        caminhos_pesados[caminho] = tamanho
                    if caminho in ignorados:
                        commit["arquivos_ignorados"].append(caminho)
            commit["pastas_pesadas"] = _pastas_acima_do_limite(
                arquivos_blob_commit, limite_bytes
            )
            commit["arquivos_pesados"].sort(
                key=lambda item: item["tamanho_bytes"], reverse=True
            )
            commit["arquivos_ignorados"] = sorted(
                set(commit["arquivos_ignorados"])
            )
            commit["arquivos_bloqueados"].sort(
                key=lambda item: item["tamanho_bytes"],
                reverse=True,
            )
            commit.pop("_objetos", None)
            commit.pop("_caminhos_objeto", None)

        tamanho_total = sum(tamanhos.get(oid, 0) for oid in objetos_totais)
        return {
            "ok": True,
            "erro": "",
            "branch": branch,
            "upstream": referencia,
            "commits": commits,
            "tamanho_total_bytes": tamanho_total,
            "arquivos_pesados": [
                {"caminho": caminho, "tamanho_bytes": tamanho}
                for caminho, tamanho in sorted(
                    caminhos_pesados.items(),
                    key=lambda item: item[1],
                    reverse=True,
                )
            ],
            "arquivos_ignorados": sorted(ignorados),
        }

    def reset_soft_ultimo_commit(self, pasta: str, cancel_event=None) -> ResultadoGit:
        """Move HEAD um commit para trás, mantendo mudanças staged e no disco."""
        return self._executar(
            ["reset", "--soft", "HEAD~1"],
            pasta,
            cancel_event=cancel_event,
        )

    def _executar(
        self,
        args: list[str],
        pasta: str = None,
        env: dict = None,
        timeout: int = 60,
        preservar_saida: bool = False,
        cancel_event=None,
        input_data: str | None = None,
    ) -> ResultadoGit:
        """Executa um comando git e retorna ResultadoGit."""
        try:
            ambiente = os.environ.copy()
            if env:
                ambiente.update(env)
            ambiente.update({
                "GIT_EDITOR": "true",
                "GIT_SEQUENCE_EDITOR": "true",
                "GIT_TERMINAL_PROMPT": "0",
            })

            comando = [self._cmd_git()] + args
            opcoes = opcoes_processo_sem_console(
                stdin=(
                    subprocess.PIPE
                    if input_data is not None
                    else subprocess.DEVNULL
                ),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if cancel_event is not None:
                if cancel_event.is_set():
                    return ResultadoGit(
                        ok=False,
                        saida="",
                        erro="Operação cancelada pelo usuário.",
                    )
                processo = subprocess.Popen(
                    comando,
                    encoding="utf-8",
                    errors="replace",
                    cwd=pasta or os.getcwd(),
                    env=ambiente,
                    **opcoes,
                )
                limite = time.monotonic() + timeout
                entrada = input_data
                while True:
                    restante = limite - time.monotonic()
                    if restante <= 0:
                        try:
                            processo.kill()
                        except OSError:
                            pass
                        processo.communicate()
                        return ResultadoGit(
                            ok=False,
                            saida="",
                            erro="Operação demorou demais.",
                        )
                    try:
                        stdout, stderr = processo.communicate(
                            input=entrada,
                            timeout=min(0.2, restante),
                        )
                        break
                    except subprocess.TimeoutExpired:
                        entrada = None
                        if cancel_event.is_set():
                            try:
                                processo.terminate()
                            except OSError:
                                pass
                            try:
                                processo.communicate(timeout=2)
                            except subprocess.TimeoutExpired:
                                try:
                                    processo.kill()
                                except OSError:
                                    pass
                                processo.communicate()
                            return ResultadoGit(
                                ok=False,
                                saida="",
                                erro=(
                                    "Operação cancelada pelo usuário. "
                                    "Confira o estado atual do Git antes de continuar."
                                ),
                            )
            else:
                resultado = subprocess.run(
                    comando,
                    input=input_data,
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=pasta or os.getcwd(),
                    env=ambiente,
                    timeout=timeout,
                    **opcoes_processo_sem_console(
                        capturar_saida=True,
                        stdin=(
                            None
                            if input_data is not None
                            else subprocess.DEVNULL
                        ),
                    ),
                )
                stdout, stderr = resultado.stdout, resultado.stderr
                returncode = resultado.returncode

            if cancel_event is not None:
                returncode = processo.returncode
            return ResultadoGit(
                ok=returncode == 0,
                saida=stdout if preservar_saida else stdout.strip(),
                erro=stderr.strip(),
            )
        except subprocess.TimeoutExpired:

            return ResultadoGit(ok=False, saida="", erro="Operação demorou demais.")

        except Exception as e:

            return ResultadoGit(ok=False, saida="", erro=str(e))

    @staticmethod
    def _git_em_execucao() -> tuple[bool | None, str]:
        """Verifica se há um processo Git ativo; falha fechada se não conseguir."""
        if os.name == "nt":
            comando = [
                "tasklist", "/FI", "IMAGENAME eq git.exe", "/FO", "CSV", "/NH"
            ]
        else:
            comando = ["ps", "-eo", "comm="]

        try:
            resultado = subprocess.run(
                comando,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
                **opcoes_processo_sem_console(capturar_saida=True),
            )
        except Exception:
            return None, "Não consegui verificar se o Git está em execução."

        if resultado.returncode != 0:
            return None, "Não consegui verificar se o Git está em execução."

        if os.name == "nt":
            try:
                processos = {
                    linha[0].strip().casefold()
                    for linha in csv.reader(resultado.stdout.splitlines())
                    if linha
                }
            except Exception:
                return None, "Não consegui verificar se o Git está em execução."
            return "git.exe" in processos, ""

        processos = {
            Path(linha.strip()).name.casefold()
            for linha in resultado.stdout.splitlines()
            if linha.strip()
        }
        git_ativos = any(
            nome == "git" or nome == "git.exe" or nome.startswith("git-")
            for nome in processos
        )
        return git_ativos, ""

    @staticmethod
    def _caminho_arquivo_index_lock(pasta: str) -> tuple[Path | None, str]:
        """Localiza index.lock em repositórios comuns e worktrees."""
        raiz = Path(pasta).resolve()
        marcador_git = raiz / ".git"

        try:
            if marcador_git.is_symlink():
                return None, "Não consegui localizar a pasta Git com segurança."

            if marcador_git.is_dir():
                diretorio_git = marcador_git
            elif marcador_git.is_file():
                conteudo = marcador_git.read_text(
                    encoding="utf-8", errors="replace"
                ).strip()
                prefixo, separador, destino = conteudo.partition(":")
                if not separador or prefixo.strip().casefold() != "gitdir":
                    return None, "Não consegui localizar a pasta Git deste projeto."
                diretorio_git = Path(destino.strip())
                if not diretorio_git.is_absolute():
                    diretorio_git = raiz / diretorio_git
                diretorio_git = diretorio_git.resolve()
            else:
                return None, "Não encontrei a pasta Git deste projeto."

            if not diretorio_git.is_dir():
                return None, "Não consegui localizar a pasta Git deste projeto."
        except OSError:
            return None, "Não consegui localizar a pasta Git deste projeto."

        return diretorio_git / "index.lock", ""

    def verificar_index_lock(self, pasta: str) -> ResultadoGit:
        """Só permite recuperação de index.lock antigo e sem Git em execução."""
        caminho_lock, erro = self._caminho_arquivo_index_lock(pasta)
        if caminho_lock is None:
            return ResultadoGit(ok=False, saida="", erro=erro)

        try:
            info = os.lstat(caminho_lock)
        except FileNotFoundError:
            return ResultadoGit(ok=True, saida="ausente", erro="")
        except OSError:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Não consegui verificar o arquivo index.lock. Nenhum arquivo foi removido.",
            )

        if not stat.S_ISREG(info.st_mode):
            return ResultadoGit(
                ok=False,
                saida="",
                erro="O arquivo index.lock não é um arquivo comum. Não o removi.",
            )

        ativo, erro_processo = self._git_em_execucao()
        if erro_processo:
            return ResultadoGit(ok=False, saida="", erro=erro_processo)
        if ativo:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Há uma operação do Git em execução. Aguarde ela terminar "
                    "e tente novamente. Não removi a trava."
                ),
            )

        idade = time.time() - info.st_mtime
        if idade < 10:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "A trava é recente. Aguarde alguns segundos e tente novamente. "
                    "Não removi nenhum arquivo."
                ),
            )

        return ResultadoGit(ok=True, saida="pronto", erro="")

    def remover_index_lock(self, pasta: str) -> ResultadoGit:
        """Revalida a trava e remove somente index.lock, nunca arquivos do projeto."""
        verificacao = self.verificar_index_lock(pasta)
        if not verificacao.ok:
            return verificacao
        if verificacao.saida == "ausente":
            return verificacao

        caminho_lock, erro = self._caminho_arquivo_index_lock(pasta)
        if caminho_lock is None:
            return ResultadoGit(ok=False, saida="", erro=erro)

        try:
            # A operação pode ter mudado desde a confirmação do usuário.
            info = os.lstat(caminho_lock)
            if not stat.S_ISREG(info.st_mode):
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro="O arquivo index.lock mudou. Não removi nenhum arquivo.",
                )

            ativo, erro_processo = self._git_em_execucao()
            if erro_processo:
                return ResultadoGit(ok=False, saida="", erro=erro_processo)
            if ativo:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        "Há uma operação do Git em execução. Aguarde ela terminar "
                        "e tente novamente. Não removi a trava."
                    ),
                )

            if time.time() - info.st_mtime < 10:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        "A trava ficou recente. Aguarde alguns segundos e tente "
                        "novamente. Não removi nenhum arquivo."
                    ),
                )

            os.remove(caminho_lock)
            return ResultadoGit(ok=True, saida="removido", erro="")
        except FileNotFoundError:
            return ResultadoGit(ok=True, saida="ausente", erro="")
        except PermissionError:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Outro programa está usando o Git deste projeto. Feche ou "
                    "aguarde o programa e tente novamente. Não removi a trava."
                ),
            )
        except OSError:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Não consegui remover a trava. Outro programa pode estar "
                    "usando o Git deste projeto. Nenhum arquivo do projeto foi apagado."
                ),
            )

    def _cmd_git(self) -> str:
        # BUG-202807-09b: capture_output=True cria reader thread (PIPE).
        # Não precisamos da saída aqui — DEVNULL evita o PIPE.
        try:
            subprocess.run(
                ["git", "--version"],
                timeout=3,
                **opcoes_processo_sem_console(),
            )

            return "git"

        except FileNotFoundError:
            for c in [
                r"C:\Program Files\Git\cmd\git.exe",
                r"C:\Program Files (x86)\Git\cmd\git.exe",
            ]:
                if os.path.exists(c):

                    return c

            return "git"

    def inicializar(self, pasta: str) -> ResultadoGit:
        """Inicializa repositório Git na pasta."""
        r = self._executar(["init", "-b", "main"], pasta)
        if not r.ok:
            # Git antigo não tem -b, tenta sem
            r = self._executar(["init"], pasta)

        return r

    def reiniciar_historico_e_enviar(
        self,
        pasta: str,
        token: str,
        cancel_event=None,
    ) -> "ResultadoGit":
        """Cria um histórico local novo, mantém os arquivos e substitui a branch remota.

        O `.git` antigo é guardado temporariamente para restauração caso qualquer
        etapa falhe. Só é removido definitivamente depois que o novo push conclui.
        `git add -A` respeita o `.gitignore` do projeto.
        """
        raiz = Path(pasta).resolve()
        git_dir = raiz / ".git"
        if not git_dir.is_dir():
            return ResultadoGit(
                ok=False, saida="",
                erro="Não foi possível reiniciar: o projeto não tem uma pasta .git válida.",
            )

        r_remote = self._executar(["remote", "get-url", "origin"], str(raiz))
        remoto = r_remote.saida.strip() if r_remote.ok else ""
        if not remoto:
            return ResultadoGit(
                ok=False, saida="",
                erro="Não foi possível reiniciar: o repositório não tem origin configurado.",
            )

        branch = self.branch_atual(str(raiz))
        r_branch = self._executar(["check-ref-format", "--branch", branch], str(raiz))
        if not r_branch.ok:
            return ResultadoGit(
                ok=False, saida="",
                erro="Não foi possível reiniciar: o nome da branch atual é inválido.",
            )

        ignore_file, erro_ignore = self._arquivo_ignore_global()
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)

        # Preserve configurações locais do autor, que ficam dentro do .git.
        autor = self._executar(["config", "--get", "user.name"], str(raiz))
        email = self._executar(["config", "--get", "user.email"], str(raiz))

        backup_dir = Path(tempfile.mkdtemp(
            prefix=".hen_git_reset_", dir=str(raiz.parent)
        ))
        backup_git = backup_dir / ".git"

        git_novo_falhou = backup_dir / ".git_novo_falhou"

        def _restaurar_antigo() -> None:
            """Restaura o Git anterior sem apagar o novo à força.

            O Windows pode manter arquivos dentro de `.git` temporariamente
            bloqueados (por exemplo, pelo antivírus). Mover o diretório inteiro
            para o backup evita que uma falha de remoção destrua a recuperação.
            """
            if not backup_git.exists():
                raise OSError(
                    f"O histórico anterior não está disponível em {backup_git}."
                )
            if git_dir.exists():
                os.replace(git_dir, git_novo_falhou)
            try:
                os.replace(backup_git, git_dir)
            except OSError:
                # Se a restauração falhar, tenta devolver o `.git` novo ao
                # projeto. O backup do histórico antigo permanece intacto.
                if git_novo_falhou.exists() and not git_dir.exists():
                    try:
                        os.replace(git_novo_falhou, git_dir)
                    except OSError:
                        pass
                raise

        def _push_foi_confirmado_no_remoto() -> bool:
            """Confirma o resultado de um push com resposta perdida/timeout."""
            r_head = self._executar(
                ["rev-parse", "HEAD"],
                str(raiz),
                timeout=10,
            )
            if not r_head.ok or not r_head.saida:
                return False
            r_remoto = self._executar_autenticado(
                ["ls-remote", "origin", f"refs/heads/{branch}"],
                str(raiz),
                token,
                timeout=15,
            )
            if not r_remoto.ok:
                return False
            hash_remoto = r_remoto.saida.split()[0] if r_remoto.saida.split() else ""
            return hash_remoto == r_head.saida.strip()

        def _concluir_push_com_backup() -> ResultadoGit:
            try:
                shutil.rmtree(backup_dir)
            except OSError as e:
                return ResultadoGit(
                    ok=True,
                    saida=(
                        "O GitHub confirmou o envio. O backup temporário do histórico "
                        f"local não pôde ser removido: {backup_dir}. Detalhe: {e}"
                    ),
                    erro="",
                )
            return ResultadoGit(
                ok=True,
                saida="Histórico local reiniciado e novo envio confirmado pelo GitHub.",
                erro="",
            )

        try:
            if cancel_event is not None and cancel_event.is_set():
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro="Operação cancelada pelo usuário.",
                )
            os.replace(git_dir, backup_git)

            r_init = self._executar(
                ["init", "--initial-branch", branch],
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_init.ok:
                # Compatibilidade com versões antigas do Git.
                r_init = self._executar(
                    ["init"],
                    str(raiz),
                    cancel_event=cancel_event,
                )
                if not r_init.ok:
                    _restaurar_antigo()
                    return r_init
                r_head = self._executar(
                    ["symbolic-ref", "HEAD", f"refs/heads/{branch}"],
                    str(raiz),
                    cancel_event=cancel_event,
                )
                if not r_head.ok:
                    _restaurar_antigo()
                    return r_head

            r_config = self._executar(
                ["remote", "add", "origin", remoto],
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_config.ok:
                _restaurar_antigo()
                return r_config

            if autor.ok and autor.saida:
                r_config = self._executar(
                    ["config", "user.name", autor.saida],
                    str(raiz),
                    cancel_event=cancel_event,
                )
                if not r_config.ok:
                    _restaurar_antigo()
                    return r_config
            if email.ok and email.saida:
                r_config = self._executar(
                    ["config", "user.email", email.saida],
                    str(raiz),
                    cancel_event=cancel_event,
                )
                if not r_config.ok:
                    _restaurar_antigo()
                    return r_config

            r_add = self._executar(
                self._args_com_ignore_global(["add", "-A"], ignore_file),
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_add.ok:
                _restaurar_antigo()
                return r_add

            r_commit = self._executar(
                ["commit", "--no-edit", "-m", "Início limpo do histórico"],
                str(raiz),
                cancel_event=cancel_event,
            )
            if not r_commit.ok:
                _restaurar_antigo()
                return r_commit

            r_push = self._executar_autenticado(
                ["push", "--force", "-u", "origin", branch],
                str(raiz),
                token,
                cancel_event=cancel_event,
            )
            if not r_push.ok:
                # Um timeout pode acontecer depois de o GitHub já ter aceitado
                # o push. Não restaurar o histórico antigo sem consultar o ref
                # remoto: isso deixaria o Git local e o GitHub divergentes.
                if _push_foi_confirmado_no_remoto():
                    return _concluir_push_com_backup()
                try:
                    _restaurar_antigo()
                except OSError as e:
                    caminho_git_novo = (
                        f"\nO Git novo, se ainda existir, está em: {git_dir}"
                        if git_dir.exists()
                        else f"\nO Git novo ficou guardado em: {git_novo_falhou}"
                    )
                    return ResultadoGit(
                        ok=False,
                        saida="",
                        erro=(
                            f"{r_push.erro}\n\n"
                            "O envio não foi confirmado e a restauração automática não "
                            "terminou. O histórico anterior continua guardado em: "
                            f"{backup_git}{caminho_git_novo}\n"
                            f"Detalhe da restauração: {e}"
                        ),
                    )
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        f"{r_push.erro}\n\n"
                        "O histórico Git anterior foi restaurado localmente; "
                        "o GitHub não confirmou o novo envio."
                    ),
                )

            try:
                shutil.rmtree(backup_dir)
            except OSError as e:
                return ResultadoGit(
                    ok=True,
                    saida=(
                        "O envio foi concluído, mas o backup temporário do histórico "
                        f"local não pôde ser removido: {backup_dir}. Detalhe: {e}"
                    ),
                    erro="",
                )
            return ResultadoGit(
                ok=True,
                saida="Histórico local reiniciado e novo envio concluído.",
                erro="",
            )
        except Exception as e:
            if backup_git.exists():
                try:
                    _restaurar_antigo()
                except OSError as erro_restauracao:
                    return ResultadoGit(
                        ok=False,
                        saida="",
                        erro=(
                            f"Falha ao reiniciar o histórico Git: {e}\n"
                            "A restauração automática não terminou. O histórico "
                            f"anterior continua guardado em: {backup_git}\n"
                            f"Detalhe da restauração: {erro_restauracao}"
                        ),
                    )
            return ResultadoGit(
                ok=False, saida="",
                erro=f"Falha ao reiniciar o histórico Git: {e}",
            )
        finally:
            if backup_dir.exists() and not backup_git.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)

    def tem_git(self, pasta: str) -> bool:
        """Verifica se a pasta já tem Git inicializado."""

        return (Path(pasta) / ".git").exists()

    @staticmethod
    def eh_repositorio_git(pasta: str) -> bool:
        """Confirma que a pasta contém metadados Git locais utilizáveis."""
        try:
            marcador = Path(pasta) / ".git"
            if marcador.is_symlink() or not marcador.is_dir():
                return False
            return (
                (marcador / "HEAD").is_file()
                and (marcador / "objects").is_dir()
                and (marcador / "refs").is_dir()
            )
        except (OSError, RuntimeError, TypeError, ValueError):
            return False

    def tem_commit(self, pasta: str) -> bool:
        """Verifica se o repositório tem um HEAD resolvível."""
        if not self.eh_repositorio_git(pasta):
            return False
        return self._executar(["rev-parse", "--verify", "HEAD"], pasta).ok

    def apagar_git_local(self, pasta: str) -> ResultadoGit:
        """Apaga somente os metadados Git do projeto, preservando seus arquivos."""
        raiz = Path(pasta).resolve()
        marcador_git = raiz / ".git"
        if not raiz.is_dir():
            return ResultadoGit(
                ok=False, saida="", erro="A pasta do projeto não existe."
            )
        if marcador_git.is_symlink() or not marcador_git.is_dir():
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Não vou apagar este Git local: .git precisa ser uma pasta "
                    "do próprio projeto. Worktrees e submódulos não são aceitos."
                ),
            )

        r_raiz_git = self._executar(
            ["rev-parse", "--show-toplevel"],
            str(raiz),
        )
        if (
            not r_raiz_git.ok
            or not r_raiz_git.saida
            or Path(r_raiz_git.saida.strip()).resolve() != raiz
        ):
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Não consegui confirmar que .git pertence à raiz deste projeto.",
            )

        git_ativo, erro_verificacao = self._git_em_execucao()
        if git_ativo is None or git_ativo:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=erro_verificacao or (
                    "Feche as operações Git em andamento antes de apagar o Git local."
                ),
            )

        try:
            backup_dir = Path(tempfile.mkdtemp(
                prefix=".hen_git_removido_",
                dir=str(raiz.parent),
            ))
            backup_git = backup_dir / ".git"
            os.replace(marcador_git, backup_git)
        except OSError as exc:
            return ResultadoGit(
                ok=False, saida="", erro=f"Não consegui isolar os metadados Git: {exc}"
            )

        try:
            shutil.rmtree(backup_git)
            backup_dir.rmdir()
        except OSError as exc:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Os arquivos do projeto foram mantidos, mas não consegui "
                    f"apagar todos os metadados Git. Verifique: {backup_dir}. "
                    f"Detalhe: {exc}"
                ),
            )

        return ResultadoGit(
            ok=True,
            saida=(
                "Git local apagado. Todos os arquivos do projeto continuam no disco; "
                "o histórico, ramificações, etiquetas e itens guardados foram removidos."
            ),
            erro="",
        )

    def definir_remoto(self, pasta: str, url: str, token: str = "") -> ResultadoGit:
        """Define o remoto com a URL original, sem incluir credenciais."""
        # Remove remoto antigo se existir
        self._executar(["remote", "remove", "origin"], pasta)

        return self._executar(
            ["remote", "add", "origin", url], pasta
        )

    def remover_remoto(self, pasta: str, nome: str = "origin") -> ResultadoGit:
        """Remove somente o vínculo remoto local; não apaga arquivos nem o Git."""
        return self._executar(["remote", "remove", nome], pasta)

    def arquivos_alterados(self, pasta: str) -> list[dict]:
        """
        Retorna lista de arquivos alterados com status simplificado.
        [{"caminho": "...", "status": "modificado"|"novo"|"deletado"}]
        """
        arquivos, _ = self.arquivos_alterados_resultado(pasta)
        return arquivos

    def arquivos_alterados_resultado(
        self, pasta: str
    ) -> tuple[list[dict], ResultadoGit]:
        """Retorna alterações e preserva erros do git status para a UI."""
        r = self._executar(["status", "--porcelain"], pasta)
        if not r.ok:
            return [], r

        arquivos = []
        mapa_status = {
            "M": "modificado", " M": "modificado",
            "A": "novo",       "??": "novo",
            "D": "deletado",   " D": "deletado",
            "R": "renomeado",  "C":  "copiado",
        }

        for linha in r.saida.splitlines():
            if not linha.strip():
                continue
            codigo = linha[:2].rstrip() or linha[:2]
            caminho = linha[3:].strip()
            status = mapa_status.get(codigo, "modificado")
            arquivos.append({"caminho": caminho, "status": status})

        return arquivos, r

    def tamanho_alteracoes_pendentes(
        self, pasta: str, cancel_event=None
    ) -> tuple[int, ResultadoGit]:
        """Estima em background o tamanho dos arquivos que serão salvos."""
        resultado = self._executar(
            ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not resultado.ok:
            return 0, resultado

        registros = resultado.saida.split("\0")
        caminhos = []
        indice = 0
        while indice < len(registros):
            registro = registros[indice]
            indice += 1
            if len(registro) < 4:
                continue
            status = registro[:2]
            caminho = registro[3:]
            if caminho and "D" not in status:
                caminhos.append(caminho)
            if "R" in status or "C" in status:
                # Em formato -z, a origem vem em um campo separado.
                indice += 1

        total = 0
        raiz = Path(pasta)
        for relativo in dict.fromkeys(caminhos):
            try:
                total += (raiz / relativo).lstat().st_size
            except OSError:
                # Arquivos removidos não acrescentam conteúdo ao commit.
                continue
        return total, ResultadoGit(ok=True, saida="", erro="")

    def salvar_versao(
        self,
        pasta: str,
        mensagem: str,
        arquivos: list[str] = None,
        caminho_arquivo_ignore: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """
        Equivalente a: git add [arquivos] + git commit -m mensagem
        Se arquivos=None, faz git add . (todos)
        """
        if not mensagem.strip():
            mensagem = "Versão salva pelo hen Editor"

        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)
        removidos = self.limpar_cache_ignore_global(
            pasta,
            caminho_arquivo=ignore_file,
            cancel_event=cancel_event,
        )
        if not removidos.ok:
            return removidos

        # A versão é parte obrigatória do mesmo ponto de restauração, mesmo
        # quando uma regra do .gitignore a tenha excluído.
        if os.path.isfile(os.path.join(pasta, "VERSION")):
            r_version = self._executar(
                self._args_com_ignore_global(
                    ["add", "-f", "--", "VERSION"],
                    ignore_file,
                ),
                pasta,
                cancel_event=cancel_event,
            )
            if not r_version.ok:
                return r_version

        # git add
        if arquivos:
            for arq in arquivos:
                r = self._executar(
                    self._args_com_ignore_global(
                        ["add", arq], ignore_file
                    ),
                    pasta,
                    cancel_event=cancel_event,
                )
                if not r.ok:

                    return r

        else:
            r = self._executar(
                self._args_com_ignore_global(["add", "."], ignore_file),
                pasta,
                cancel_event=cancel_event,
            )
            if not r.ok:

                return r

        # git commit

        return self._executar(
            ["commit", "--no-edit", "-m", mensagem],
            pasta,
            cancel_event=cancel_event,
        )

    def _validar_ignorados_pendentes(
        self,
        pasta: str,
        ignore_file: str,
        cancel_event=None,
        ate_hash: str | None = None,
    ) -> ResultadoGit:
        analise = self.commits_pendentes(
            pasta,
            caminho_arquivo_ignore=ignore_file,
            cancel_event=cancel_event,
        )
        if not analise.get("ok"):
            return ResultadoGit(
                ok=False,
                saida="",
                erro=analise.get("erro") or "Não consegui verificar os commits pendentes.",
            )

        commits = analise.get("commits", [])
        if ate_hash:
            selecionados = []
            encontrado = False
            for commit in commits:
                selecionados.append(commit)
                if commit["hash_completo"] == ate_hash:
                    encontrado = True
                    break
            if not encontrado:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro="A versão selecionada não está entre os commits pendentes.",
                )
            commits = selecionados

        ignorados = set()
        arquivos_acima_limite = {}
        for commit in commits:
            for item in commit.get("arquivos_bloqueados", []):
                caminho = str(item.get("caminho", "")).strip()
                if caminho and any(
                    motivo in {".gitignore", "Ignore Global"}
                    for motivo in item.get("motivos", [])
                ):
                    ignorados.add(caminho)
            ignorados.update(
                str(caminho).strip()
                for caminho in commit.get("arquivos_ignorados", [])
                if str(caminho).strip()
            )
            for item in commit.get("arquivos_pesados", []):
                caminho = str(item.get("caminho", "")).strip()
                tamanho = int(item.get("tamanho_bytes", 0) or 0)
                if caminho and tamanho >= LIMITE_ARQUIVO_GIT_GRANDE_BYTES:
                    anterior = arquivos_acima_limite.get(caminho, 0)
                    arquivos_acima_limite[caminho] = max(anterior, tamanho)
            for item in commit.get("arquivos_bloqueados", []):
                caminho = str(item.get("caminho", "")).strip()
                tamanho = int(item.get("tamanho_bytes", 0) or 0)
                motivos = set(item.get("motivos", []))
                if (
                    caminho
                    and not item.get("eh_pasta")
                    and tamanho >= LIMITE_ARQUIVO_GIT_GRANDE_BYTES
                    and any("100 MB" in motivo for motivo in motivos)
                ):
                    anterior = arquivos_acima_limite.get(caminho, 0)
                    arquivos_acima_limite[caminho] = max(anterior, tamanho)

        if arquivos_acima_limite:
            lista = "\n".join(
                f"• {caminho} — {tamanho:,} bytes"
                for caminho, tamanho in sorted(
                    arquivos_acima_limite.items(),
                    key=lambda item: (-item[1], item[0].casefold()),
                )
            )
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Envio bloqueado: arquivos individuais atingem o limite "
                    "de 100 MiB:\n"
                    f"{lista}\n"
                    "Use a limpeza do histórico no painel Enviar para removê-los."
                ),
            )
        aviso = ""
        if ignorados:
            lista = "\n".join(
                f"• {caminho}" for caminho in sorted(ignorados)[:10]
            )
            aviso = (
                "Aviso: os commits pendentes contêm arquivos listados no "
                ".gitignore / Ignore Global"
                + (f":\n{lista}" if lista else "")
            )
        return ResultadoGit(ok=True, saida=aviso, erro="")

    @staticmethod
    def _push_rejeitado_por_historico_divergente(erro: str) -> bool:
        texto = (erro or "").casefold()
        return any(marcador in texto for marcador in (
            "non-fast-forward",
            "fetch first",
            "tip of your current branch is behind",
            "updates were rejected because the remote contains work",
            "avanço não rápido",
            "histórico remoto contém alterações",
        ))

    def _caminho_git(self, pasta: str, nome: str) -> Path | None:
        resultado = self._executar(["rev-parse", "--git-path", nome], pasta)
        if not resultado.ok or not resultado.saida.strip():
            return None
        caminho = Path(resultado.saida.strip())
        if not caminho.is_absolute():
            caminho = Path(pasta) / caminho
        return caminho

    def _estado_sincronizacao_pendente(self, pasta: str) -> str:
        for nome in ("rebase-merge", "rebase-apply"):
            caminho = self._caminho_git(pasta, nome)
            if caminho is not None and caminho.exists():
                return "rebase"
        caminho_merge = self._caminho_git(pasta, "MERGE_HEAD")
        if caminho_merge is not None and caminho_merge.exists():
            return "merge"
        return ""

    def _arquivos_em_conflito(self, pasta: str) -> list[str]:
        resultado = self._executar(
            ["diff", "--name-only", "--diff-filter=U", "-z"],
            pasta,
            preservar_saida=True,
        )
        if not resultado.ok:
            return []
        return [
            caminho
            for caminho in resultado.saida.split("\0")
            if caminho
        ]

    def _abortar_sincronizacao_pendente(self, pasta: str) -> ResultadoGit:
        estado = self._estado_sincronizacao_pendente(pasta)
        if not estado:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Não consegui identificar um rebase ou merge pendente para abortar.",
            )
        resultado = self._executar(
            ["rebase", "--abort"] if estado == "rebase"
            else ["merge", "--abort"],
            pasta,
            timeout=30,
        )
        if not resultado.ok:
            return resultado
        if self._estado_sincronizacao_pendente(pasta):
            return ResultadoGit(
                ok=False,
                saida="",
                erro=f"O Git ainda indica um {estado} pendente após o abort.",
            )
        return ResultadoGit(ok=True, saida="", erro="")

    def _resultado_conflito_sincronizacao(
        self,
        pasta: str,
        hash_versao: str = "",
    ) -> ResultadoGit | None:
        arquivos = self._arquivos_em_conflito(pasta)
        if not arquivos:
            return None
        abortado = self._abortar_sincronizacao_pendente(pasta)
        lista = "\n".join(f"• {caminho}" for caminho in arquivos)
        if not abortado.ok:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "O Git encontrou conflito nos arquivos abaixo, mas não "
                    "conseguiu limpar o estado pendente. Não tente outro push "
                    "até verificar o repositório.\n"
                    f"{lista}\n\nDetalhe do abort: {abortado.erro}"
                ),
                tipo="falha_abortar_sincronizacao",
                arquivos_conflito=arquivos,
                hash_versao=hash_versao,
            )
        return ResultadoGit(
            ok=False,
            saida="",
            erro=(
                "Conflito de arquivo durante a sincronização. "
                "O rebase/merge pendente foi abortado com segurança.\n"
                f"{lista}"
            ),
            tipo="conflito_sincronizacao",
            arquivos_conflito=arquivos,
            hash_versao=hash_versao,
        )

    def _falha_com_estado_pendente(
        self,
        pasta: str,
        resultado_git: ResultadoGit,
        hash_versao: str = "",
    ) -> ResultadoGit:
        if not self._estado_sincronizacao_pendente(pasta):
            return resultado_git
        abortado = self._abortar_sincronizacao_pendente(pasta)
        return ResultadoGit(
            ok=False,
            saida="",
            erro=(
                "A sincronização falhou com uma operação Git pendente. "
                f"Abort: {abortado.erro or 'concluído'}\n"
                f"Detalhe original: {resultado_git.erro}"
            ),
            tipo=(
                "falha_sincronizacao"
                if abortado.ok
                else "falha_abortar_sincronizacao"
            ),
            hash_versao=hash_versao,
        )

    def _baixar_para_sincronizacao(
        self,
        pasta: str,
        token: str,
        branch: str,
        cancel_event=None,
        hash_versao: str = "",
    ) -> ResultadoGit:
        rebase = self._executar_autenticado(
            [
                "pull", "--rebase", "--autostash", "--no-edit",
                "origin", branch,
            ],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if rebase.ok:
            return rebase
        if cancel_event is not None and cancel_event.is_set():
            return rebase

        conflito = self._resultado_conflito_sincronizacao(
            pasta, hash_versao=hash_versao
        )
        if conflito is not None:
            return conflito
        if self._estado_sincronizacao_pendente(pasta):
            return self._falha_com_estado_pendente(
                pasta, rebase, hash_versao=hash_versao
            )

        fallback = self._executar_autenticado(
            [
                "pull", "--no-edit", "--no-rebase", "--autostash",
                "origin", branch,
            ],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if fallback.ok:
            return fallback
        conflito = self._resultado_conflito_sincronizacao(
            pasta, hash_versao=hash_versao
        )
        return conflito or self._falha_com_estado_pendente(
            pasta, fallback, hash_versao=hash_versao
        )

    def _enviar_com_sincronizacao(
        self,
        pasta: str,
        token: str,
        branch: str,
        argumentos_push: list[str],
        cancel_event=None,
    ) -> ResultadoGit:
        primeiro_push = self._executar_autenticado(
            argumentos_push,
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if (
            primeiro_push.ok
            or not self._push_rejeitado_por_historico_divergente(
                primeiro_push.erro
            )
        ):
            return primeiro_push

        sincronizacao = self._baixar_para_sincronizacao(
            pasta, token, branch, cancel_event=cancel_event
        )
        if not sincronizacao.ok:
            return sincronizacao
        segundo_push = self._executar_autenticado(
            argumentos_push,
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if not segundo_push.ok:
            return segundo_push
        return ResultadoGit(
            ok=True,
            saida="Sincronizado com o GitHub e enviado com sucesso.",
            erro="",
            sincronizado=True,
        )

    def _enviar_versao_seletiva_sincronizada(
        self,
        pasta: str,
        token: str,
        branch: str,
        hash_versao: str,
        cancel_event=None,
        preferencia: str = "",
    ) -> ResultadoGit:
        """Rebaseia somente até a versão escolhida, sem mover a branch local."""
        fetch = self._executar_autenticado(
            ["fetch", "origin", branch],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if not fetch.ok:
            return fetch

        ancestral_local = self._executar(
            ["merge-base", "--is-ancestor", hash_versao, "HEAD"],
            pasta,
            cancel_event=cancel_event,
        )
        if not ancestral_local.ok:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="A versão selecionada não pertence mais à branch local atual.",
            )
        ancestral_remoto = self._executar(
            ["merge-base", "--is-ancestor", hash_versao, f"origin/{branch}"],
            pasta,
            cancel_event=cancel_event,
        )
        if ancestral_remoto.ok:
            return ResultadoGit(
                ok=True,
                saida="A versão selecionada já está publicada no GitHub.",
                erro="",
                sincronizado=True,
            )

        caminho_temporario = tempfile.mkdtemp(
            prefix="hen_git_sync_",
            dir=str(Path(pasta).resolve().parent),
        )
        os.rmdir(caminho_temporario)
        branch_temporaria = f"hen-sync-{uuid.uuid4().hex[:12]}"
        worktree_criada = False
        resultado_final = ResultadoGit(
            ok=False,
            saida="",
            erro="Não foi possível preparar a sincronização seletiva.",
            hash_versao=hash_versao,
        )
        try:
            criar = self._executar(
                [
                    "worktree", "add", "-b", branch_temporaria,
                    caminho_temporario, hash_versao,
                ],
                pasta,
                cancel_event=cancel_event,
            )
            if not criar.ok:
                resultado_final = criar
                return resultado_final
            worktree_criada = True

            upstream = self._executar(
                [
                    "branch", "--set-upstream-to",
                    f"origin/{branch}", branch_temporaria,
                ],
                caminho_temporario,
            )
            if not upstream.ok:
                resultado_final = upstream
                return resultado_final

            if preferencia:
                # Durante rebase, "theirs" é o commit local reaplicado;
                # "ours" é a branch remota usada como nova base.
                estrategia = "theirs" if preferencia == "local" else "ours"
                sincronizacao = self._executar_autenticado(
                    [
                        "rebase", "--autostash",
                        f"--strategy-option={estrategia}",
                        f"origin/{branch}",
                    ],
                    caminho_temporario,
                    token,
                    cancel_event=cancel_event,
                )
            else:
                sincronizacao = self._executar_autenticado(
                    ["pull", "--rebase", "--autostash", "--no-edit"],
                    caminho_temporario,
                    token,
                    cancel_event=cancel_event,
                )
            if not sincronizacao.ok:
                conflito = self._resultado_conflito_sincronizacao(
                    caminho_temporario,
                    hash_versao=hash_versao,
                )
                if conflito is not None:
                    resultado_final = conflito
                    return resultado_final
                if preferencia or (
                    cancel_event is not None and cancel_event.is_set()
                ):
                    resultado_final = self._falha_com_estado_pendente(
                        caminho_temporario,
                        sincronizacao,
                        hash_versao=hash_versao,
                    )
                    return resultado_final
                fallback = self._executar_autenticado(
                    ["pull", "--no-edit", "--no-rebase", "--autostash"],
                    caminho_temporario,
                    token,
                    cancel_event=cancel_event,
                )
                if not fallback.ok:
                    conflito = self._resultado_conflito_sincronizacao(
                        caminho_temporario,
                        hash_versao=hash_versao,
                    )
                    resultado_final = conflito or self._falha_com_estado_pendente(
                        caminho_temporario,
                        fallback,
                        hash_versao=hash_versao,
                    )
                    return resultado_final

            push = self._executar_autenticado(
                [
                    "push", "origin",
                    f"{branch_temporaria}:refs/heads/{branch}",
                ],
                caminho_temporario,
                token,
                cancel_event=cancel_event,
            )
            if not push.ok:
                resultado_final = push
                return resultado_final
            resultado_final = ResultadoGit(
                ok=True,
                saida="Sincronizado com o GitHub e enviado com sucesso.",
                erro="",
                sincronizado=True,
            )
            return resultado_final
        finally:
            if worktree_criada:
                if self._estado_sincronizacao_pendente(caminho_temporario):
                    if not resultado_final.ok:
                        resultado_final.erro = (
                            f"{resultado_final.erro}\nEstado temporário mantido em: "
                            f"{caminho_temporario}"
                        )
                else:
                    remocao = self._executar(
                        ["worktree", "remove", "--force", caminho_temporario],
                        pasta,
                        timeout=30,
                    )
                    if not remocao.ok:
                        shutil.rmtree(caminho_temporario, ignore_errors=True)
                        self._executar(
                            ["worktree", "prune"], pasta, timeout=30
                        )
                    self._executar(
                        ["branch", "-D", branch_temporaria],
                        pasta,
                        timeout=30,
                    )
            elif Path(caminho_temporario).exists():
                shutil.rmtree(caminho_temporario, ignore_errors=True)

    def resolver_conflito_push(
        self,
        pasta: str,
        token: str,
        preferencia: str,
        hash_versao: str = "",
        cancel_event=None,
    ) -> ResultadoGit:
        """Conclui o envio após a escolha explícita de um lado do conflito."""
        if preferencia not in {"local", "github"}:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Escolha inválida para resolver o conflito de envio.",
            )
        branch = self.branch_atual(pasta)
        if hash_versao:
            return self._enviar_versao_seletiva_sincronizada(
                pasta,
                token,
                branch,
                hash_versao,
                cancel_event=cancel_event,
                preferencia=preferencia,
            )

        fetch = self._executar_autenticado(
            ["fetch", "origin", branch],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if not fetch.ok:
            return fetch
        # Em rebase, "theirs" é o commit local reaplicado; "ours" é o
        # GitHub, usado como nova base.
        estrategia = "theirs" if preferencia == "local" else "ours"
        rebase = self._executar_autenticado(
            [
                "rebase", "--autostash", f"--strategy-option={estrategia}",
                f"origin/{branch}",
            ],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if not rebase.ok:
            conflito = self._resultado_conflito_sincronizacao(pasta)
            return conflito or self._falha_com_estado_pendente(pasta, rebase)
        push = self._executar_autenticado(
            ["push", "-u", "origin", branch],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if not push.ok:
            return push
        return ResultadoGit(
            ok=True,
            saida="Sincronizado com o GitHub e enviado com sucesso.",
            erro="",
            sincronizado=True,
        )

    def enviar_para_github(
        self,
        pasta: str,
        token: str,
        caminho_arquivo_ignore: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """Envia usando autenticação GitHub via ambiente do subprocesso."""
        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)
        limpeza = self.limpar_cache_ignore_global(
            pasta,
            caminho_arquivo=ignore_file,
            cancel_event=cancel_event,
        )
        if not limpeza.ok:
            return limpeza
        valido = self._validar_ignorados_pendentes(
            pasta, ignore_file, cancel_event=cancel_event
        )
        if not valido.ok:
            return valido

        branch = self.branch_atual(pasta)

        r = self._enviar_com_sincronizacao(
            pasta,
            token,
            branch,
            ["push", "-u", "origin", branch],
            cancel_event=cancel_event,
        )
        for tentativa in range(2):
            if r.ok or "Operação demorou demais" not in r.erro:
                break
            if cancel_event is not None and cancel_event.wait(1):
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        "Operação cancelada pelo usuário. "
                        "Confira o estado do GitHub antes de continuar."
                    ),
                )
            if cancel_event is None:
                time.sleep(1)
            r = self._executar_autenticado(
                ["push", "-u", "origin", branch],
                pasta,
                token,
                cancel_event=cancel_event,
            )

        return r

    def enviar_ate_versao(
        self,
        pasta: str,
        token: str,
        hash_versao: str,
        caminho_arquivo_ignore: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """Envia a branch até um commit, sem reescrever o histórico remoto."""
        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)
        limpeza = self.limpar_cache_ignore_global(
            pasta,
            caminho_arquivo=ignore_file,
            cancel_event=cancel_event,
        )
        if not limpeza.ok:
            return limpeza
        valido = self._validar_ignorados_pendentes(
            pasta,
            ignore_file,
            cancel_event=cancel_event,
            ate_hash=hash_versao,
        )
        if not valido.ok:
            return valido

        r_branch = self._executar(
            ["branch", "--show-current"], pasta,
            cancel_event=cancel_event,
        )
        branch = r_branch.saida.strip()
        if not r_branch.ok or not branch:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Não há uma ramificação local ativa para enviar.",
            )
        primeiro_push = self._executar_autenticado(
            ["push", "origin", f"{hash_versao}:{branch}"],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if (
            primeiro_push.ok
            or not self._push_rejeitado_por_historico_divergente(
                primeiro_push.erro
            )
        ):
            return primeiro_push
        return self._enviar_versao_seletiva_sincronizada(
            pasta,
            token,
            branch,
            hash_versao,
            cancel_event=cancel_event,
        )

    def enviar_forcado(
        self,
        pasta: str,
        token: str,
        caminho_arquivo_ignore: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """git push --force origin <branch_atual>.
        Usa --force (não --force-with-lease) porque o ref local pode estar
        desatualizado — o usuário já confirmou que quer sobrescrever o remoto.
        """
        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)
        limpeza = self.limpar_cache_ignore_global(
            pasta,
            caminho_arquivo=ignore_file,
            cancel_event=cancel_event,
        )
        if not limpeza.ok:
            return limpeza
        valido = self._validar_ignorados_pendentes(
            pasta, ignore_file, cancel_event=cancel_event
        )
        if not valido.ok:
            return valido

        branch = self.branch_atual(pasta)

        return self._executar_autenticado(
            ["push", "--force", "-u", "origin", branch],
            pasta,
            token,
            cancel_event=cancel_event,
        )

    def baixar_e_reenviar(
        self,
        pasta: str,
        token: str,
        cancel_event=None,
    ) -> ResultadoGit:
        """Atualiza sem editor interativo e tenta publicar a branch local."""
        branch = self.branch_atual(pasta)

        r_pull = self._baixar_para_sincronizacao(
            pasta, token, branch, cancel_event=cancel_event
        )
        if not r_pull.ok:
            return r_pull

        push = self._executar_autenticado(
            ["push", "-u", "origin", branch],
            pasta,
            token,
            cancel_event=cancel_event,
        )
        if not push.ok:
            return push
        return ResultadoGit(
            ok=True,
            saida="Sincronizado com o GitHub e enviado com sucesso.",
            erro="",
            sincronizado=True,
        )

    def atualizar_projeto(
        self,
        pasta: str,
        token: str = "",
        cancel_event=None,
    ) -> ResultadoGit:
        """git pull --no-edit origin <branch_atual> sem abrir um editor."""
        branch = self.branch_atual(pasta)

        return self._executar_autenticado(
            ["pull", "--no-edit", "origin", branch],
            pasta,
            token,
            cancel_event=cancel_event,
        )

    def baixar_projeto(self, url: str, destino: str, token: str) -> ResultadoGit:
        """Clona com autenticação do ambiente, preservando a URL original."""
        return self._executar_autenticado(
            ["clone", url, destino], None, token
        )

    def executar_autenticado(
        self,
        args: list[str],
        pasta: str | None,
        token: str,
    ) -> ResultadoGit:
        """Executa uma operação Git adicional sem expor a credencial.

        Consumidores internos que precisam de comandos não cobertos por um
        método específico (por exemplo, publicar uma tag) devem usar esta API
        em vez de montar URL/ambiente com token.
        """
        return self._executar_autenticado(args, pasta, token)

    @staticmethod
    def _url_eh_github(url: str) -> bool:
        texto = str(url or "").strip()
        if re.match(r"^git@github\.com:", texto, re.IGNORECASE):
            return True
        try:
            return (urlsplit(texto).hostname or "").casefold() == "github.com"
        except ValueError:
            return False

    def _operacao_usa_github(self, args: list[str], pasta: str | None) -> bool:
        if any(self._url_eh_github(str(arg)) for arg in args):
            return True
        if pasta and "origin" in args:
            remoto = self._executar(
                ["remote", "get-url", "origin"],
                pasta,
                {"GIT_TERMINAL_PROMPT": "0"},
                timeout=10,
            )
            return remoto.ok and self._url_eh_github(remoto.saida)
        return False

    def _executar_autenticado(
        self,
        args: list[str],
        pasta: str | None,
        token: str,
        timeout: int = 60,
        cancel_event=None,
    ) -> ResultadoGit:
        """Executa GitHub HTTPS com autenticação no ambiente do subprocesso."""
        usa_github = self._operacao_usa_github(args, pasta)
        if not usa_github:
            return self._executar(
                args,
                pasta,
                {"GIT_TERMINAL_PROMPT": "0"},
                timeout=timeout,
                cancel_event=cancel_event,
            )
        from .git_config import config_github

        sessao = config_github()
        token = sessao.token if sessao.esta_logado() else ""
        if not token:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="Nenhuma conta GitHub autenticada ativa.",
            )

        try:
            config_count = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
        except ValueError:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="GIT_CONFIG_COUNT contém um valor inválido.",
            )
        if config_count < 0:
            return ResultadoGit(
                ok=False,
                saida="",
                erro="GIT_CONFIG_COUNT não pode ser negativo.",
            )

        b64 = base64.b64encode(
            f"x-access-token:{token}".encode("utf-8")
        ).decode("ascii")
        ambiente = {
            "GIT_TERMINAL_PROMPT": "0",
            "GCM_INTERACTIVE": "never",
            "GIT_CONFIG_COUNT": str(config_count + 2),
            f"GIT_CONFIG_KEY_{config_count}": "credential.helper",
            f"GIT_CONFIG_VALUE_{config_count}": "",
            f"GIT_CONFIG_KEY_{config_count + 1}": (
                "http.https://github.com/.extraheader"
            ),
            f"GIT_CONFIG_VALUE_{config_count + 1}": (
                f"AUTHORIZATION: basic {b64}"
            ),
        }
        configuracoes_url = [
            "-c",
            "url.https://github.com/.insteadOf=git@github.com:",
            "-c",
            "url.https://github.com/.insteadOf=ssh://git@github.com/",
        ]
        resultado = self._executar(
            [*configuracoes_url, *args],
            pasta,
            ambiente,
            timeout=timeout,
            cancel_event=cancel_event,
        )

        def _ocultar_credencial(texto: str) -> str:
            texto = str(texto or "")
            return texto.replace(token, "[credencial omitida]").replace(
                b64, "[credencial omitida]"
            )

        return ResultadoGit(
            ok=resultado.ok,
            saida=_ocultar_credencial(resultado.saida),
            erro=_ocultar_credencial(resultado.erro),
        )

    def historico(
        self,
        pasta: str,
        limite: int = 20,
        cancel_event=None,
    ) -> list[dict]:
        """
        Retorna lista de versões salvas.
        [{"hash": ..., "mensagem": ..., "autor": ..., "data": ...}]
        """
        if not self.eh_repositorio_git(pasta):
            return []

        formato = "%H|%h|%s|%an|%cd"
        r = self._executar(
            [
                "log",
                "--date=format-local:%d/%m/%Y %H:%M",
                f"--max-count={limite}",
                f"--format={formato}",
            ],
            pasta,
            cancel_event=cancel_event,
        )
        if not r.ok or not r.saida:

            return []

        versoes = []
        for linha in r.saida.splitlines():
            partes = linha.split("|", 4)
            if len(partes) == 5:
                match_versao = re.match(
                    r"^\s*(v?\d+\.\d+\.\d+)\s*[—-]\s*",
                    partes[2],
                    re.IGNORECASE,
                )
                versoes.append({
                    "hash_completo": partes[0],
                    "hash_curto":    partes[1],
                    "mensagem":      partes[2],
                    "autor":         partes[3],
                    "quando":        partes[4],
                    "versao":        match_versao.group(1) if match_versao else "",
                })

        dados_por_commit = {}
        versoes_sem_cache = []
        for versao in versoes:
            hash_commit = versao["hash_completo"]
            dados_cache = _obter_cache_historico(hash_commit)
            if dados_cache is None:
                versoes_sem_cache.append(versao)
            else:
                dados_por_commit[hash_commit] = dados_cache

        objetos_por_commit = {}
        caminhos_por_commit = {}
        commits_processados = set()
        todos_objetos = set()
        for versao in versoes_sem_cache:
            hash_commit = versao["hash_completo"]
            objetos = self._executar(
                ["rev-list", "--objects", f"{hash_commit}^..{hash_commit}"],
                pasta,
                preservar_saida=True,
                cancel_event=cancel_event,
            )
            if not objetos.ok:
                objetos = self._executar(
                    ["rev-list", "--objects", hash_commit],
                    pasta,
                    preservar_saida=True,
                    cancel_event=cancel_event,
                )
            if not objetos.ok:
                continue
            ids = set()
            caminhos = []
            for registro in objetos.saida.splitlines():
                oid, separador, caminho = registro.partition(" ")
                if oid:
                    ids.add(oid)
                    todos_objetos.add(oid)
                    if separador and caminho:
                        caminhos.append((oid, caminho))
            objetos_por_commit[hash_commit] = ids
            caminhos_por_commit[hash_commit] = caminhos
            commits_processados.add(hash_commit)

        tamanhos = {}
        tipos = {}
        tamanhos_disponiveis = True
        if todos_objetos:
            r_tamanhos = self._executar(
                ["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)"],
                pasta,
                preservar_saida=True,
                cancel_event=cancel_event,
                input_data="\n".join(sorted(todos_objetos)) + "\n",
            )
            if r_tamanhos.ok:
                for linha in r_tamanhos.saida.splitlines():
                    partes = linha.split()
                    if len(partes) != 3:
                        continue
                    try:
                        tipos[partes[0]] = partes[1]
                        tamanhos[partes[0]] = int(partes[2])
                    except ValueError:
                        continue
            else:
                tamanhos_disponiveis = False

        if tamanhos_disponiveis:
            for versao in versoes_sem_cache:
                hash_commit = versao["hash_completo"]
                if hash_commit not in commits_processados:
                    continue
                ids_blobs = {
                    oid for oid in objetos_por_commit.get(hash_commit, set())
                    if tipos.get(oid) == "blob"
                }
                arquivos_blob = []
                vistos = set()
                for oid, caminho in caminhos_por_commit.get(hash_commit, []):
                    if oid not in ids_blobs or (oid, caminho) in vistos:
                        continue
                    vistos.add((oid, caminho))
                    arquivos_blob.append((caminho, tamanhos.get(oid, 0)))
                dados_cache = (
                    sum(tamanhos.get(oid, 0) for oid in ids_blobs),
                    tuple(arquivos_blob),
                )
                dados_por_commit[hash_commit] = dados_cache
                _guardar_cache_historico(hash_commit, dados_cache)

        caminhos_blob = sorted({
            caminho
            for _tamanho, arquivos in dados_por_commit.values()
            for caminho, _bytes in arquivos
        })
        ignorados = {}
        if caminhos_blob:
            ignore_file, _erro_ignore = self._arquivo_ignore_global()
            if ignore_file:
                ignorados, _resultado_ignore = self._consultar_regras_ignoradas(
                    pasta,
                    caminhos_blob,
                    ignore_file,
                    cancel_event=cancel_event,
                )

        for versao in versoes:
            hash_commit = versao["hash_completo"]
            dados_cache = dados_por_commit.get(hash_commit)
            versao["tamanho_bytes"] = (
                dados_cache[0]
                if dados_cache is not None
                else (None if not tamanhos_disponiveis else 0)
            )
            versao["arquivos_bloqueados"] = []
            arquivos_blob_commit = []
            arquivos_cache = dados_cache[1] if dados_cache is not None else ()
            for caminho, tamanho in arquivos_cache:
                arquivos_blob_commit.append({
                    "caminho": caminho, "tamanho_bytes": tamanho,
                })
                detalhe_ignore = ignorados.get(caminho, {})
                motivos = []
                if detalhe_ignore:
                    motivos.append(detalhe_ignore.get("origem", ".gitignore"))
                if tamanho >= LIMITE_ARQUIVO_GIT_GRANDE_BYTES:
                    motivos.append("> 100 MB")
                if motivos:
                    versao["arquivos_bloqueados"].append({
                        "caminho": caminho,
                        "tamanho_bytes": tamanho,
                        "motivos": motivos,
                    })
            avisos_caminhos = {
                item["caminho"] for item in versao["arquivos_bloqueados"]
            }
            for pasta_pesada in _pastas_acima_do_limite(
                arquivos_blob_commit,
                LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
            ):
                if pasta_pesada["caminho"] not in avisos_caminhos:
                    versao["arquivos_bloqueados"].append({
                        **pasta_pesada,
                        "motivos": ["> 100 MB"],
                        "eh_pasta": True,
                    })

        return versoes

    def historico_arquivo(self, pasta: str, arquivo_relativo: str, limite: int = 50) -> list[dict]:
        """
        Retorna commits que tocaram um arquivo específico.
        Usa --name-only para capturar o caminho REAL do arquivo em cada
        commit (necessário quando o arquivo foi renomeado ou movido).
        """
        formato = "%H|%h|%s|%ar|%ad"
        r = self._executar(
            ["log", "--follow", f"--max-count={limite}",
             f"--format={formato}", "--date=format:%d/%m/%Y %H:%M",
             "--name-only",
             "--", arquivo_relativo],
            pasta,
        )
        if not r.ok or not r.saida.strip():
            return []

        versoes = []
        # --name-only intercala linhas de commit com linhas de filename:
        #   <hash40>|<hash_curto>|<mensagem>|<relativo>|<data>   ← linha de commit
        #   (linha em branco)
        #   <caminho/do/arquivo/naquele/commit>                   ← filename
        #   (linha em branco)
        #   <próximo commit...>
        # Parser linha a linha: identifica linha de commit pelo hash de 40 hex chars.
        commit_atual = None
        for linha in r.saida.splitlines():
            linha = linha.strip()
            if not linha:
                continue
            partes = linha.split("|", 4)
            if (len(partes) == 5
                    and len(partes[0]) == 40
                    and all(c in "0123456789abcdef" for c in partes[0])):
                # nova linha de commit — salva o anterior
                if commit_atual:
                    versoes.append(commit_atual)
                commit_atual = {
                    "hash_completo":     partes[0],
                    "hash_curto":        partes[1],
                    "mensagem":          partes[2],
                    "quando":            partes[4],
                    "caminho_no_commit": arquivo_relativo,  # padrão; sobrescrito abaixo
                }
            elif commit_atual:
                # primeira linha não-vazia após o commit = caminho do arquivo naquele momento
                commit_atual["caminho_no_commit"] = linha.replace("\\", "/")
        if commit_atual:
            versoes.append(commit_atual)
        return versoes

    def conteudo_arquivo_em(self, pasta: str, hash_completo: str, arquivo_relativo: str):
        """
        Retorna o conteúdo de um arquivo em um commit específico.
        Usa: git show <hash>:<arquivo_relativo>
        Retorna None em caso de falha.
        """
        r = self._executar(
            ["show", f"{hash_completo}:{arquivo_relativo}"],
            pasta,
        )
        if r.ok:
            return r.saida
        return None

    def restaurar_versao(
        self,
        pasta: str,
        hash_versao: str,
        cancel_event=None,
    ) -> ResultadoGit:
        """Restaura para uma versão anterior (git checkout <hash> .)"""

        return self._executar(
            ["checkout", hash_versao, "--", "."],
            pasta,
            cancel_event=cancel_event,
        )

    def tem_conflitos(self, pasta: str) -> bool:
        r = self._executar(["diff", "--name-only", "--diff-filter=U"], pasta)

        return bool(r.saida.strip())

    def branch_atual(self, pasta: str) -> str:
        if not self.eh_repositorio_git(pasta):
            return "main"
        r = self._executar(["branch", "--show-current"], pasta)

        return r.saida.strip() or "main"

    def limpar_cache_gitignore(
        self,
        pasta: str,
        caminho_arquivo_ignore: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """
        Remove do índice Git arquivos rastreados que qualquer regra de ignore
        aplicável bloqueia: .gitignore do projeto, excludes global e info/exclude.
        Não apaga arquivos físicos; a remoção do índice precisa de commit.
        """
        ignore_file, erro_ignore = self._arquivo_ignore_global(
            caminho_arquivo_ignore
        )
        if not ignore_file:
            return ResultadoGit(ok=False, saida="", erro=erro_ignore)
        r = self._executar(
            self._args_com_ignore_global(
                ["ls-files", "-c", "-i", "--exclude-standard", "-z"],
                ignore_file,
            ),
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not r.ok:
            return ResultadoGit(ok=False, saida="", erro=r.erro)

        arquivos = [item for item in r.saida.split("\0") if item]
        return self._remover_arquivos_do_indice(
            pasta, arquivos, cancel_event=cancel_event
        )

    def limpar_bloqueados_cache_git(
        self,
        pasta: str,
        caminho_arquivo_ignore: str | None = None,
        cancel_event=None,
    ) -> ResultadoGit:
        """Alias público usado pelo botão Ignore Global do painel Git."""
        return self.limpar_cache_gitignore(
            pasta,
            caminho_arquivo_ignore=caminho_arquivo_ignore,
            cancel_event=cancel_event,
        )

    def apagar_versao(
        self,
        pasta: str,
        hash_versao: str,
        token: str = "",
        cancel_event=None,
    ) -> "ResultadoGit":
        """
        Remove um commit específico do histórico local.
        - Se for o commit mais recente (HEAD): usa git reset --mixed HEAD~1
          (arquivos voltam para não-staged, não são apagados do disco)
        - Se for um commit anterior: usa git rebase --onto para pular o commit
        Após remover localmente, se token fornecido faz force-push para GitHub.
        """
        r_head = self._executar(
            ["rev-parse", "HEAD"],
            pasta,
            cancel_event=cancel_event,
        )
        if not r_head.ok:
            return ResultadoGit(ok=False, saida="", erro="Não foi possível obter HEAD")

        head_hash = r_head.saida.strip()

        # Verifica se o commit a apagar é o HEAD
        eh_head = (
            head_hash == hash_versao
            or head_hash.startswith(hash_versao)
            or hash_versao.startswith(head_hash[:len(hash_versao)])
        )

        estado = self._executar(
            ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
            pasta,
            preservar_saida=True,
            cancel_event=cancel_event,
        )
        if not estado.ok:
            return ResultadoGit(
                ok=False,
                saida="",
                erro=(
                    "Não consegui verificar alterações locais antes de apagar "
                    f"a versão: {estado.erro}"
                ),
            )

        guardou_alteracoes = False
        if estado.saida:
            r_stash_antes = self._executar(
                ["rev-parse", "--verify", "--quiet", "refs/stash"],
                pasta,
                cancel_event=cancel_event,
            )
            hash_stash_antes = (
                r_stash_antes.saida.strip() if r_stash_antes.ok else ""
            )
            r_stash = self._executar(
                ["stash", "push", "-u", "-m", "hen-ide-auto-stash-apagar"],
                pasta,
                cancel_event=cancel_event,
            )
            if not r_stash.ok:
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=(
                        "Não consegui guardar alterações locais antes de apagar "
                        f"a versão: {r_stash.erro}"
                    ),
                )
            r_stash_depois = self._executar(
                ["rev-parse", "--verify", "--quiet", "refs/stash"],
                pasta,
                cancel_event=cancel_event,
            )
            hash_stash_depois = (
                r_stash_depois.saida.strip() if r_stash_depois.ok else ""
            )
            guardou_alteracoes = bool(
                hash_stash_depois and hash_stash_depois != hash_stash_antes
            )

        def _restaurar_stash():
            if not guardou_alteracoes:
                return ResultadoGit(ok=True, saida="", erro="")
            return self._executar(["stash", "pop"], pasta)

        if eh_head:
            r = self._executar(
                ["reset", "--mixed", "HEAD~1"],
                pasta,
                cancel_event=cancel_event,
            )
        else:
            branch = self.branch_atual(pasta)
            # git rebase --onto <commit>^ <commit> — pula o commit alvo.
            r = self._executar(
                ["rebase", "--onto", f"{hash_versao}^", hash_versao, branch],
                pasta,
                cancel_event=cancel_event,
            )
            if not r.ok:
                self._executar(["rebase", "--abort"], pasta)

        if not r.ok:
            r_stash_pop = _restaurar_stash()
            erro_stash = (
                "\nAs alterações continuam guardadas no stash automático: "
                f"{r_stash_pop.erro}"
                if guardou_alteracoes and not r_stash_pop.ok
                else ""
            )
            erro_operacao = (
                f"Rebase falhou (possível conflito): {r.erro}"
                if not eh_head else r.erro
            )
            return ResultadoGit(
                ok=False,
                saida=r.saida,
                erro=f"{erro_operacao}{erro_stash}",
            )

        r_stash_pop = _restaurar_stash()
        if not r_stash_pop.ok:
            return ResultadoGit(
                ok=False,
                saida=(
                    "O histórico local foi reescrito; as alterações continuam "
                    "guardadas no stash."
                ),
                erro=(
                    "Não consegui restaurar as alterações após apagar a versão. "
                    "Use o stash hen-ide-auto-stash-apagar para recuperá-las: "
                    f"{r_stash_pop.erro}"
                ),
            )

        # Force-push se token fornecido
        if token:
            branch = self.branch_atual(pasta)
            r_push = self._executar_autenticado(
                ["push", "--force-with-lease", "origin", branch],
                pasta, token,
                cancel_event=cancel_event,
            )
            if not r_push.ok:
                return ResultadoGit(
                    ok=True,
                    saida=f"Commit removido localmente, mas falha ao atualizar GitHub: {r_push.erro}",
                    erro="",
                )

        return ResultadoGit(ok=True, saida="Versão removida com sucesso", erro="")
