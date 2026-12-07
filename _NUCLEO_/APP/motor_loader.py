"""Catálogo, perfis e carregamento controlado dos motores da hen IDE."""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, Iterable

from _NUCLEO_.contratos import (
    CapabilityUnavailable,
    MotorAusente,
    MotorDependenciaIndisponivel,
    MotorDesativado,
    MotorEstado,
    MotorFalhou,
    MotorIndisponivel,
)

_LOGGER = logging.getLogger("hen.motores")
_CONFIG_PADRAO = Path(__file__).resolve().parents[1] / "perfis_motores.json"
_ALIAS_CAPACIDADES = {
    "git": "GITS",
    "abertura_de_editor": "EDITORES",
    "buscas": "BUSCAS",
    "terminais": "TERMINAIS",
}


@dataclass(frozen=True)
class MotorSpec:
    """Metadados de um motor sem importar o pacote correspondente."""

    pacote: str
    modulo: str
    simbolo: str | None = None
    dependencias: tuple[str, ...] = ()
    capacidades_opcionais: tuple[str, ...] = ()
    nome_exibicao: str = ""
    descricao: str = ""


CATALOGO_MOTORES: dict[str, MotorSpec] = {
    "EDITORES": MotorSpec(
        "_MOTORES_.EDITORES",
        "_MOTORES_.EDITORES.Editor",
        "CodeEditor",
        capacidades_opcionais=("buscas", "terminais"),
        nome_exibicao="Editor",
        descricao="Edita código e oferece recursos de navegação e linguagem.",
    ),
    "TERMINAIS": MotorSpec(
        "_MOTORES_.TERMINAIS",
        "_MOTORES_.TERMINAIS",
        capacidades_opcionais=("EDITORES", "AMBIENTE_python", "VENV_HEN"),
        nome_exibicao="Terminal",
        descricao="Executa projetos, comandos, tarefas e depuração.",
    ),
    "GITS": MotorSpec(
        "_MOTORES_.GITS",
        "_MOTORES_.GITS.git_ui",
        "PainelGitHub",
        nome_exibicao="Git e GitHub",
        descricao="Gerencia repositórios, branches, histórico e GitHub.",
    ),
    "BUSCAS": MotorSpec(
        "_MOTORES_.BUSCAS",
        "_MOTORES_.BUSCAS.motor_busca",
        "MotorBusca",
        dependencias=("EDITORES",),
        nome_exibicao="Busca",
        descricao="Localiza arquivos, texto, linhas e símbolos.",
    ),
    "AMBIENTE_python": MotorSpec(
        "_MOTORES_.AMBIENTE_python",
        "_MOTORES_.AMBIENTE_python",
        nome_exibicao="Ambiente Python",
        descricao="Seleciona interpretadores e gerencia a venv do projeto.",
    ),
    "EXECUTAVEL": MotorSpec(
        "_MOTORES_.EXECUTAVEL",
        "_MOTORES_.EXECUTAVEL.executavel_explorer",
        "ExecutavelExplorer",
        dependencias=("TERMINAIS",),
        nome_exibicao="Executável",
        descricao="Configura e cria builds executáveis do projeto.",
    ),
    "VENV_HEN": MotorSpec(
        "_MOTORES_._VENV_HEN_",
        "_MOTORES_._VENV_HEN_.painel",
        "PainelVenvhen",
        nome_exibicao="Venv Compartilhada",
        descricao="Administra o ambiente Python compartilhado da IDE.",
    ),
    "INTELIGENCIA_ARTIFICIAL": MotorSpec(
        "_MOTORES_.INTELIGENCIA_ARTIFICIAL",
        "_MOTORES_.INTELIGENCIA_ARTIFICIAL.Ias.painel_ia",
        "PainelIA",
        nome_exibicao="Inteligência Artificial",
        descricao="Oferece assistentes, agentes e ferramentas de IA.",
    ),
    "SAC": MotorSpec(
        "_MOTORES_.SAC",
        "_MOTORES_.SAC.painel_sac",
        "PainelSAC",
        capacidades_opcionais=(
            "abertura_de_editor", "terminais", "GITS", "INTELIGENCIA_ARTIFICIAL",
        ),
        nome_exibicao="SAC",
        descricao="Analisa o projeto, mantém contexto e gera documentação.",
    ),
    "TRADUTOR": MotorSpec(
        "_MOTORES_.TRADUTOR",
        "_MOTORES_.TRADUTOR.tradutor_erros",
        "traduzir",
        nome_exibicao="Tradução offline",
        descricao="Traduz mensagens técnicas para português sem conexão.",
    ),
    "NAVEGADOR": MotorSpec(
        "_MOTORES_.NAVEGADOR",
        "_MOTORES_.NAVEGADOR",
        nome_exibicao="Navegador",
        descricao="Abre páginas web em abas integradas à IDE.",
    ),
}

MOTORES_DIAGNOSTICO = (
    ("EDITORES", "EDITORES"),
    ("TERMINAIS", "TERMINAIS"),
    ("GIT", "GITS"),
    ("BUSCA", "BUSCAS"),
    ("AMBIENTE_python", "AMBIENTE_python"),
    ("EXECUTAVEL", "EXECUTAVEL"),
    ("VENV_COMPARTILHADA", "VENV_HEN"),
    ("INTELIGENCIA_ARTIFICIAL", "INTELIGENCIA_ARTIFICIAL"),
    ("SAC", "SAC"),
    ("TRADUTOR", "TRADUTOR"),
    ("NAVEGADOR", "NAVEGADOR"),
)


PRESETS_MOTORES: dict[str, frozenset[str]] = {
    "Todos": frozenset(CATALOGO_MOTORES),
    "Só Editor": frozenset({"EDITORES", "TRADUTOR"}),
    "Editor + IA": frozenset(
        {"EDITORES", "INTELIGENCIA_ARTIFICIAL", "TRADUTOR"}
    ),
    "Editor + SAC": frozenset({"EDITORES", "SAC", "TRADUTOR"}),
    "Editor + Git": frozenset({"EDITORES", "GITS", "TRADUTOR"}),
    "Editor + Terminal": frozenset({"EDITORES", "TERMINAIS", "TRADUTOR"}),
    "Só IA": frozenset({"INTELIGENCIA_ARTIFICIAL", "TRADUTOR"}),
    "Só SAC": frozenset({"SAC", "TRADUTOR"}),
    "Só Navegador": frozenset({"NAVEGADOR", "TRADUTOR"}),
    "Editor + Navegador": frozenset({"EDITORES", "NAVEGADOR", "TRADUTOR"}),
}


def normalizar_selecao_motores(
    salvos: Iterable[str] | None,
) -> tuple[set[str], set[str]]:
    """Normaliza seleções antigas sem considerar FILE_TREE um motor opcional."""
    catalogo = set(CATALOGO_MOTORES)
    if not isinstance(salvos, (list, tuple, set, frozenset)):
        return catalogo, set()
    selecionados = {str(nome) for nome in salvos}
    selecionados.discard("FILE_TREE")
    return selecionados & catalogo, selecionados - catalogo


def dependencias_faltantes(
    motores_ativos: Iterable[str],
) -> dict[str, tuple[str, ...]]:
    """Lista dependências obrigatórias desligadas sem alterar a seleção."""
    ativos = set(motores_ativos)
    desconhecidos = ativos - set(CATALOGO_MOTORES)
    if desconhecidos:
        raise ValueError(f"Motores desconhecidos: {', '.join(sorted(desconhecidos))}.")
    return {
        nome: tuple(dep for dep in spec.dependencias if dep not in ativos)
        for nome, spec in CATALOGO_MOTORES.items()
        if nome in ativos and any(dep not in ativos for dep in spec.dependencias)
    }


def _ler_configuracao(caminho: str | os.PathLike | None = None) -> dict[str, Any]:
    arquivo = Path(caminho) if caminho else _CONFIG_PADRAO
    try:
        with arquivo.open("r", encoding="utf-8") as fp:
            config = json.load(fp)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Não foi possível ler os perfis de motores: {arquivo}: {exc}") from exc

    perfis = config.get("perfis")
    perfil_padrao = config.get("perfil_ativo")
    if not isinstance(perfis, dict) or not isinstance(perfil_padrao, str):
        raise ValueError("A configuração de motores precisa de 'perfil_ativo' e 'perfis'.")
    for nome, valores in perfis.items():
        if not isinstance(valores, dict):
            raise ValueError(f"O perfil {nome!r} precisa ser um objeto de motores.")
        # Perfis antigos incluíam FILE_TREE, agora parte permanente do núcleo.
        valores.pop("FILE_TREE", None)
        valores.setdefault("TRADUTOR", True)
        desconhecidos = set(valores) - set(CATALOGO_MOTORES)
        if desconhecidos:
            raise ValueError(f"Perfil {nome!r} contém motores desconhecidos: {sorted(desconhecidos)}")
        if any(not isinstance(ativo, bool) for ativo in valores.values()):
            raise ValueError(f"Todos os estados de motores do perfil {nome!r} devem ser booleanos.")
    if perfil_padrao not in perfis:
        raise ValueError(f"Perfil padrão desconhecido: {perfil_padrao!r}.")
    return config


def _perfil_da_linha_de_comando(argv: list[str]) -> str | None:
    for indice, argumento in enumerate(argv):
        if argumento.startswith("--perfil-motores="):
            return argumento.split("=", 1)[1]
        if argumento == "--perfil-motores" and indice + 1 < len(argv):
            return argv[indice + 1]
    return None


class MotorLoader:
    """Resolve perfis e importa motores somente quando o perfil permite."""

    def __init__(
        self,
        perfil: str | None = None,
        *,
        caminho_config: str | os.PathLike | None = None,
        ambiente: dict[str, str] | None = None,
        argv: list[str] | None = None,
        motores_ativos: Iterable[str] | None = None,
        processar_eventos=None,
        ao_progredir: Callable[[str], None] | None = None,
    ):
        self._processar_eventos = (
            processar_eventos if callable(processar_eventos) else None
        )
        self._ao_progredir = (
            ao_progredir if callable(ao_progredir) else None
        )
        self._config = _ler_configuracao(caminho_config)
        env = os.environ if ambiente is None else ambiente
        args = sys.argv[1:] if argv is None else argv
        perfil_cli = _perfil_da_linha_de_comando(args)
        perfil_env = env.get("HEN_PERFIL_MOTORES")
        if motores_ativos is not None:
            escolhido = perfil or self._config["perfil_ativo"]
            self.origem_perfil = "seletor visual"
        elif perfil:
            escolhido = perfil
            self.origem_perfil = "explícito"
        elif perfil_cli:
            escolhido = perfil_cli
            self.origem_perfil = "CLI"
        elif perfil_env:
            escolhido = perfil_env
            self.origem_perfil = "ENV"
        else:
            escolhido = self._config["perfil_ativo"]
            self.origem_perfil = "padrão"

        perfis = self._config["perfis"]
        if escolhido not in perfis:
            raise ValueError(
                f"Perfil de motores desconhecido: {escolhido!r}. "
                f"Perfis disponíveis: {', '.join(sorted(perfis))}."
            )

        self.perfil = escolhido
        configurado = perfis[escolhido]
        if motores_ativos is None:
            self._ativos = {
                nome: bool(configurado.get(nome, False))
                for nome in CATALOGO_MOTORES
            }
        else:
            selecionados = set(motores_ativos)
            selecionados.discard("FILE_TREE")
            desconhecidos = selecionados - set(CATALOGO_MOTORES)
            if desconhecidos:
                raise ValueError(
                    "Seleção contém motores desconhecidos: "
                    f"{', '.join(sorted(desconhecidos))}."
                )
            self._ativos = {
                nome: nome in selecionados for nome in CATALOGO_MOTORES
            }
            self.origem_perfil = "seletor visual"
        self.motores_solicitados = tuple(
            nome for nome in CATALOGO_MOTORES if self._ativos[nome]
        )
        self._estados = {
            nome: (
                MotorEstado.DISPONIVEL if ativo else MotorEstado.DESATIVADO
            )
            for nome, ativo in self._ativos.items()
        }
        self._carregados: dict[tuple[str, str], Any] = {}
        self._motivos_estado: dict[str, str] = {}
        self._bloqueios = self._validar_dependencias()

    def _validar_dependencias(self) -> dict[str, tuple[str, ...]]:
        bloqueios: dict[str, tuple[str, ...]] = {}
        for nome, spec in CATALOGO_MOTORES.items():
            if not self._ativos[nome]:
                continue
            desligadas = tuple(dep for dep in spec.dependencias if not self._ativos[dep])
            if desligadas:
                bloqueios[nome] = desligadas
                self._estados[nome] = MotorEstado.BLOQUEADO
                self._motivos_estado[nome] = (
                    "dependência(s) obrigatória(s) desativada(s): "
                    + ", ".join(desligadas)
                )
                _LOGGER.warning(
                    "Perfil %s habilita %s sem dependência obrigatória: %s. "
                    "O motor não será habilitado automaticamente.",
                    self.perfil,
                    nome,
                    ", ".join(desligadas),
                )
        return bloqueios

    def motor_ativo(self, nome: str) -> bool:
        self._validar_nome(nome)
        return self._ativos[nome] and nome not in self._bloqueios

    def capacidade_disponivel(self, motor: str, capacidade: str) -> bool:
        """Consulta uma integração opcional sem torná-la dependência obrigatória."""
        self._validar_nome(motor)
        if capacidade not in CATALOGO_MOTORES[motor].capacidades_opcionais:
            raise KeyError(
                f"{capacidade!r} não é uma capacidade opcional catalogada para {motor!r}."
            )
        motor_capacidade = _ALIAS_CAPACIDADES.get(capacidade, capacidade)
        if motor_capacidade not in CATALOGO_MOTORES:
            return False
        return self.motor_ativo(motor_capacidade)

    def estado(self, nome: str) -> MotorEstado:
        self._validar_nome(nome)
        return self._estados[nome]

    def estados(self) -> dict[str, MotorEstado]:
        return dict(self._estados)

    def motivo_estado(self, nome: str) -> str | None:
        self._validar_nome(nome)
        return self._motivos_estado.get(nome)

    def resumo_diagnostico(self) -> tuple[tuple[str, str], ...]:
        """Retorna os motores na ordem e com os nomes usados no LOG_."""
        resumo = []
        for rotulo, nome in MOTORES_DIAGNOSTICO:
            estado = self._estados[nome]
            if estado == MotorEstado.DESATIVADO:
                status = "DESATIVADO pelo perfil"
            elif estado in {
                MotorEstado.AUSENTE,
                MotorEstado.FALHOU,
                MotorEstado.BLOQUEADO,
                MotorEstado.ENCERRADO,
            }:
                motivo = self._motivos_estado.get(nome) or estado.value
                status = f"ERRO: {motivo}"
            else:
                # DISPONIVEL significa habilitado e sem falha; alguns motores
                # só instanciam o painel quando o usuário solicita o recurso.
                status = "ATIVO"
            resumo.append((rotulo, status))
        return tuple(resumo)

    def dependencias_invalidas(self) -> dict[str, tuple[str, ...]]:
        return dict(self._bloqueios)

    def _validar_nome(self, nome: str) -> None:
        if nome not in CATALOGO_MOTORES:
            raise KeyError(f"Motor desconhecido: {nome!r}.")

    def _ceder_eventos(self) -> None:
        """Permite que a UI repinte entre importações, sem tornar Qt obrigatório."""
        if self._processar_eventos is None:
            return
        try:
            self._processar_eventos()
        except Exception:
            _LOGGER.exception("Falha ao processar eventos entre motores.")

    def _notificar_progresso(self, nome: str, alvo: str) -> None:
        if self._ao_progredir is None:
            return
        callback = self._ao_progredir
        try:
            callback(f"Carregando motor {nome}: {alvo.rsplit('.', 1)[-1]}...")
        except Exception:
            _LOGGER.exception("Falha ao reportar progresso do motor %s.", nome)

    def carregar_modulo(self, nome: str, submodulo: str | None = None):
        self._validar_nome(nome)
        if not self._ativos[nome]:
            self._estados[nome] = MotorEstado.DESATIVADO
            raise MotorDesativado(nome, f"desativado no perfil {self.perfil!r}.")
        if nome in self._bloqueios:
            deps = self._bloqueios[nome]
            raise MotorDependenciaIndisponivel(
                nome,
                f"dependência(s) obrigatória(s) desativada(s): {', '.join(deps)}.",
            )

        spec = CATALOGO_MOTORES[nome]
        alvo = f"{spec.pacote}.{submodulo}" if submodulo else spec.modulo
        chave = (nome, alvo)
        if chave in self._carregados:
            return self._carregados[chave]

        for dependencia in spec.dependencias:
            try:
                self.carregar_modulo(dependencia)
            except MotorIndisponivel as exc:
                self._estados[nome] = MotorEstado.BLOQUEADO
                self._motivos_estado[nome] = (
                    f"a dependência {dependencia} não está disponível: {exc}"
                )
                raise MotorDependenciaIndisponivel(
                    nome,
                    f"a dependência {dependencia} não está disponível: {exc}",
                ) from exc

        self._estados[nome] = MotorEstado.INICIANDO
        self._notificar_progresso(nome, alvo)
        try:
            modulo = import_module(alvo)
        except ModuleNotFoundError as exc:
            if exc.name and (alvo == exc.name or alvo.startswith(exc.name + ".")):
                self._estados[nome] = MotorEstado.AUSENTE
                self._motivos_estado[nome] = (
                    f"pacote ausente ({exc.name}); perfil={self.perfil!r}."
                )
                self._ceder_eventos()
                raise MotorAusente(
                    nome,
                    f"pacote ausente ({exc.name}); perfil={self.perfil!r}.",
                ) from exc
            self._estados[nome] = MotorEstado.FALHOU
            self._motivos_estado[nome] = f"falha ao importar {alvo}: {exc!r}"
            _LOGGER.exception("Falha real ao importar o motor %s (%s).", nome, alvo)
            self._ceder_eventos()
            raise MotorFalhou(
                nome,
                f"falha ao importar {alvo}: {exc!r}",
                exc,
            ) from exc
        except Exception as exc:
            self._estados[nome] = MotorEstado.FALHOU
            self._motivos_estado[nome] = f"falha ao importar {alvo}: {exc!r}"
            _LOGGER.exception("Falha real ao importar o motor %s (%s).", nome, alvo)
            self._ceder_eventos()
            raise MotorFalhou(
                nome,
                f"falha ao importar {alvo}: {exc!r}",
                exc,
            ) from exc

        self._carregados[chave] = modulo
        self._estados[nome] = MotorEstado.DISPONIVEL
        self._motivos_estado.pop(nome, None)
        self._ceder_eventos()
        return modulo

    def carregar_motor(self, nome: str):
        spec = CATALOGO_MOTORES[nome]
        modulo = self.carregar_modulo(nome)
        if spec.simbolo is None:
            return modulo
        try:
            return getattr(modulo, spec.simbolo)
        except AttributeError as exc:
            self._estados[nome] = MotorEstado.FALHOU
            self._motivos_estado[nome] = (
                f"símbolo obrigatório {spec.simbolo!r} ausente em {spec.modulo}."
            )
            _LOGGER.exception("Símbolo %s não encontrado no motor %s.", spec.simbolo, nome)
            raise MotorFalhou(
                nome,
                f"símbolo obrigatório {spec.simbolo!r} ausente em {spec.modulo}.",
                exc,
            ) from exc

    def marcar_ativo(self, nome: str) -> None:
        self._validar_nome(nome)
        self._estados[nome] = MotorEstado.ATIVO
        self._motivos_estado.pop(nome, None)

    def marcar_falhou(self, nome: str, motivo: str | None = None) -> None:
        self._validar_nome(nome)
        self._estados[nome] = MotorEstado.FALHOU
        if motivo:
            self._motivos_estado[nome] = str(motivo)

    def marcar_encerrado(self, nome: str) -> None:
        self._validar_nome(nome)
        self._estados[nome] = MotorEstado.ENCERRADO


def carregar_painel_git(loader: MotorLoader | None = None):
    """Compatibilidade para chamadas antigas; novos usos devem carregar GITS."""
    loader = loader or MotorLoader()
    try:
        return loader.carregar_motor("GITS")
    except MotorIndisponivel as exc:
        return CapabilityUnavailable("git", str(exc))
