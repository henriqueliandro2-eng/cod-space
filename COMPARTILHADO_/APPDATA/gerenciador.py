# 📁 COMPARTILHADO_.APPDATA/gerenciador.py
"""
COMPARTILHADO_.APPDATA/gerenciador.py

GerenciadorAppData — Singleton Facade do AppData da hen IDE.

É o ponto único de acesso aos dados da instalação ativa no Roaming.
Nenhum módulo da IDE deve montar caminhos de AppData na mão.
Todos consultam esta classe.

Uso:
    from COMPARTILHADO_.APPDATA import appdata
    caminho = appdata.estado_editor
    appdata.restaurar_padrao("tema")

Inicialização (uma vez, em main.py ou MainWindow.__init__):
    from COMPARTILHADO_.APPDATA import appdata
    appdata.inicializar()
"""

import os
import re
import shlex
import shutil
import sys
import json
from glob import glob
from importlib.metadata import distributions
from CONFIGURA_ import (
    PASTA_APPDATA,
    PASTA_ESTADO,
    PASTA_LOGS,
    PASTA_IA,
    PASTA_SAC,
    PASTA_TEMPLATES,
    PASTA_SEGURANCA,
    PASTA_VENV_HEN,
    PASTA_TAREFAS,
    PASTA_NAVEGADOR,
    ARQUIVO_LAYOUT,
    ARQUIVO_RECENTES,
    ARQUIVO_SESSAO,
    ARQUIVO_TAREFAS_GLOBAIS,
)
from COMPARTILHADO_.APPDATA.estrutura import garantir_estrutura
# ─── Mapeamento: componente → nome do arquivo ativo dentro de AppData/ ────────
# O nome é relativo a PASTA_APPDATA (usa "/" mesmo no Windows — os.path.join
# normaliza na hora de montar o caminho).
#
# Os padrões de fábrica são mantidos em CONFIGURA_/defaults/. Os demais
# componentes vêm direto de CONFIGURA_/, a fonte de verdade do projeto.

_MAPA_RESTORE: dict[str, str] = {
    "tema":         "temas/tema_padrao.json",
    "configurar":   "configuracoes/configurar.json",
    "atalhos":      "configuracoes/atalhos.json",
    "autocomplete": "configuracoes/autocomplete.json",
    "perfil":       "configuracoes/perfil.json",
    "nucleo":       "configuracoes/nucleo.json",
}

class GerenciadorAppData:
    """
    Singleton — instância única durante toda a vida do processo.

    Responsabilidades:
      - Garantir a estrutura de pastas/arquivos do AppData (inicializar)
      - Expor caminhos canônicos como propriedades (nunca strings soltas)
      - Restaurar configurações ao padrão de fábrica (restaurar_padrao)
    """

    _instancia: "GerenciadorAppData | None" = None

    def __init__(self) -> None:
        self._inicializado: bool = False
        self._pasta_configura: str = ""

    # ─── Singleton ───────────────────────────────────────────────────────────

    @classmethod
    def instancia(cls) -> "GerenciadorAppData":
        """Retorna (ou cria) a instância única do gerenciador."""
        if cls._instancia is None:
            cls._instancia = cls()

        return cls._instancia

    # ─── Inicialização ───────────────────────────────────────────────────────

    # ⚠️  except genérico vazio
    def inicializar(self) -> None:
        """
        Garante a estrutura completa do AppData.
        Deve ser chamado UMA vez na inicialização da IDE.
        Idempotente: chamadas subsequentes retornam imediatamente.
        """
        if self._inicializado:

            return

        import CONFIGURA_ as _cfg_mod
        pasta_configura = os.path.dirname(_cfg_mod.__file__)
        self._pasta_configura = pasta_configura

        criados = garantir_estrutura(PASTA_APPDATA, pasta_configura)

        if criados:
            try:
                from LOG_.log import log
                for p in criados:
                    log.ok("GerenciadorAppData", "inicializar",
                           f"estrutura criada: {p}")
            except Exception:
                pass

        self._inicializado = True

    # ─── Propriedades — AppData raiz ─────────────────────────────────────────

    @property
    def raiz(self) -> str:
        """Raiz da instalação ativa, separada entre sandbox e produção."""

        return PASTA_APPDATA

    @property
    def layout(self) -> str:
        """layout.json — larguras de splitters e tema Qt ativo."""

        return ARQUIVO_LAYOUT

    @property
    def recentes(self) -> str:
        """recentes.json — histórico de projetos recentes."""

        return ARQUIVO_RECENTES

    @property
    def sessao(self) -> str:
        """sessao.json — abas e projeto da última sessão."""

        return ARQUIVO_SESSAO

    @property
    def tarefas_globais(self) -> str:
        """tarefas.json — tarefas globais da IDE."""

        return ARQUIVO_TAREFAS_GLOBAIS

    @property
    def github_config(self) -> str:
        """github_config.json — token OAuth GitHub."""

        return os.path.join(PASTA_SEGURANCA, "github_config.json")

    def caminho_leitura(
        self, caminho_canonico: str, *legados: str, validar_json: bool = False
    ) -> str:
        """Resolve um caminho de leitura, preferindo o novo e sem mover fontes."""
        for caminho in (caminho_canonico, *legados):
            if not os.path.isfile(caminho):
                continue
            if not validar_json:
                return caminho
            try:
                if os.path.getsize(caminho) == 0:
                    continue
                with open(caminho, encoding="utf-8") as arquivo:
                    json.load(arquivo)
                return caminho
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
                continue
        return caminho_canonico

    def copiar_arquivo_legado(
        self, caminho_canonico: str, caminho_legado: str, validar_json: bool = False
    ) -> str:
        """Copia um arquivo legado válido sem remover nem substituir nenhum dado."""
        origem = self.caminho_leitura(
            caminho_legado, validar_json=validar_json
        )
        if os.path.isfile(caminho_canonico):
            if not validar_json:
                return caminho_canonico
            try:
                with open(caminho_canonico, encoding="utf-8") as arquivo:
                    json.load(arquivo)
                return caminho_canonico
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
                return origem
        if not os.path.isfile(origem) or origem == caminho_canonico:
            return origem
        try:
            os.makedirs(os.path.dirname(caminho_canonico), exist_ok=True)
            with open(origem, "rb") as entrada, open(caminho_canonico, "xb") as saida:
                shutil.copyfileobj(entrada, saida)
            shutil.copystat(origem, caminho_canonico)
        except OSError:
            return origem
        return self.caminho_leitura(
            caminho_canonico, origem, validar_json=validar_json
        )

    # ─── Propriedades — subpastas ────────────────────────────────────────────

    @property
    def conf_bakup(self) -> str:
        """_conf_bakup/ — backups automáticos das configurações globais."""

        return os.path.join(PASTA_APPDATA, "_conf_bakup")

    @property
    def estado(self) -> str:
        """estado/ — layout, projetos recentes e sessão."""
        return PASTA_ESTADO

    @property
    def logs(self) -> str:
        """logs/ — arquivos de diagnóstico da IDE e dos workers."""
        return PASTA_LOGS

    @property
    def ia(self) -> str:
        """ia/ — perguntas, prompts e provedores configurados."""
        return PASTA_IA

    @property
    def sac(self) -> str:
        """sac/ — prompts e dados locais do SAC."""
        return PASTA_SAC

    @property
    def templates(self) -> str:
        """templates/ — modelos de projeto do usuário."""
        return PASTA_TEMPLATES

    @property
    def seguranca(self) -> str:
        """seguranca/ — credenciais e configuração de integrações."""
        return PASTA_SEGURANCA

    @property
    def estado_editor(self) -> str:
        """estado_editor/ — estado salvo por arquivo (cursor, scroll, BPs)."""

        return os.path.join(PASTA_APPDATA, "estado_editor")

    @property
    def estado_editor_hen(self) -> str:
        """Subpasta de estado usada pelo editor hen."""
        return os.path.join(self.estado_editor, "estado_editor_hen")

    @property
    def configuracoes(self) -> str:
        """configuracoes/ — JSONs editáveis pelo usuário (atalhos, tema de
        UI, perfil, núcleo, autocomplete) — os mesmos da aba "Configurações"
        do menu."""

        return os.path.join(PASTA_APPDATA, "configuracoes")

    @property
    def tarefas(self) -> str:
        """tarefas/ — scripts e tarefas do usuário (Twitch e futuros)."""

        return PASTA_TAREFAS

    @property
    def autocompletar(self) -> str:
        """autocompletar/ — templates de autocompletar editáveis pelo usuário."""

        return os.path.join(PASTA_APPDATA, "autocompletar")

    @property
    def temas(self) -> str:  # IMP-04
        """temas/ — temas instalados e baixados pelo usuário."""

        return os.path.join(PASTA_APPDATA, "temas")

    @property
    def navegador(self) -> str:
        """navegador/ — perfil, cache e dados persistentes do navegador integrado."""

        return PASTA_NAVEGADOR

    # ─── Propriedades — venv compartilhada ───────────────────────────────────

    @property
    def venv_compartilhada(self) -> str:
        """_venv_hen_/ — venv de pacotes globais do usuário da hen."""

        return PASTA_VENV_HEN

    @property
    def python_compartilhado(self) -> str:
        """
        Caminho do executável Python da venv compartilhada.
        O arquivo pode não existir se a venv ainda não foi criada.
        """
        if sys.platform == "win32":

            return os.path.join(PASTA_VENV_HEN, "Scripts", "python.exe")

        return os.path.join(PASTA_VENV_HEN, "bin", "python")

    @property
    def venv_compartilhada_existe(self) -> bool:
        """True se a venv compartilhada já foi criada."""

        return os.path.isfile(self.python_compartilhado)

    @staticmethod
    def _normalizar_nome_pacote(nome: str) -> str:
        """Normaliza nomes de distribuição conforme a convenção do pip."""

        return re.sub(r"[-_.]+", "-", nome).lower()

    def pacotes_venv_instalados(self) -> set[str]:
        """Lista distribuições encontradas somente na venv compartilhada."""

        raiz = self.venv_compartilhada
        candidatos = [
            os.path.join(raiz, "Lib", "site-packages"),
            *glob(os.path.join(raiz, "lib", "python*", "site-packages")),
        ]
        caminhos = [
            caminho
            for caminho in dict.fromkeys(candidatos)
            if os.path.isdir(caminho)
        ]

        instalados: set[str] = set()
        for distribuicao in distributions(path=caminhos):
            nome = distribuicao.metadata.get("Name")
            if nome:
                instalados.add(self._normalizar_nome_pacote(nome))
        return instalados

    @classmethod
    def comando_venv_instalado(
        cls, comando: str, instalados: set[str] | list[str] | tuple[str, ...]
    ) -> bool:
        """Verifica se todos os pacotes de uma especificação pip estão instalados."""

        try:
            tokens = shlex.split(comando)
        except ValueError:
            return False

        opcoes_com_valor = {
            "-c",
            "-e",
            "-f",
            "--constraint",
            "--editable",
            "--extra-index-url",
            "--find-links",
            "--index-url",
            "--trusted-host",
        }
        nomes_requeridos: set[str] = set()
        ignorar_proximo = False
        for token in tokens:
            if ignorar_proximo:
                ignorar_proximo = False
                continue
            if token in opcoes_com_valor:
                ignorar_proximo = True
                continue
            if token.startswith("-") or "://" in token:
                continue

            nome = re.split(r"[<>=!~;]", token, maxsplit=1)[0]
            nome = nome.split("[", maxsplit=1)[0].strip()
            if nome:
                nomes_requeridos.add(cls._normalizar_nome_pacote(nome))

        if not nomes_requeridos:
            return False

        nomes_instalados = {
            cls._normalizar_nome_pacote(str(nome)) for nome in instalados
        }
        return nomes_requeridos.issubset(nomes_instalados)

    # ─── Restore ─────────────────────────────────────────────────────────────

    def _resolver_origem_restore(self, componente: str) -> str | None:
        """
        Resolve o caminho de origem (arquivo de fábrica) para *componente*.

        "tema" e "configurar" vêm de CONFIGURA_/defaults/. Os demais
        componentes usam seus arquivos de referência em CONFIGURA_/.
        """
        nome_relativo = _MAPA_RESTORE.get(componente)
        if nome_relativo is None:

            return None

        pasta_configura = self._pasta_configura
        if not pasta_configura:
            # inicializar() ainda não rodou — resolve na hora, sem cachear.
            import CONFIGURA_ as _cfg_mod
            pasta_configura = os.path.dirname(_cfg_mod.__file__)

        if componente == "tema":
            return os.path.join(
                pasta_configura, "defaults", "temas", "tema_padrao.json"
            )
        if componente == "configurar":
            return os.path.join(pasta_configura, "defaults", "configurar.json")

        return os.path.join(pasta_configura, nome_relativo)

    # ⚠️  função grande (60 linhas) | except genérico vazio
    def restaurar_padrao(self, componente: str) -> bool:
        """
        Restaura um arquivo de configuração ao padrão de fábrica.

        componente : "tema" | "configurar" | "atalhos" | "autocomplete" | "nucleo" | "perfil"

        A fonte de fábrica é lida direto de CONFIGURA_/ (ou, no caso de
        "tema", do pacote de temas pré-instalados) — nunca de uma cópia
        pré-extraída em AppData/. Isso garante que "Restaurar Padrões"
        sempre reflita a versão de fábrica atual, mesmo depois de uma
        atualização da IDE.

        Retorna True em sucesso, False em falha (arquivo de fábrica ausente,
        componente desconhecido, erro de I/O).

        ⚠ O chamador é responsável por disparar o hot-reload após restaurar.
        """
        if componente not in _MAPA_RESTORE:
            try:
                from LOG_.log import log
                log.aviso("GerenciadorAppData", "restaurar_padrao",
                          f"componente desconhecido: '{componente}'")
            except Exception:
                pass

            return False

        src = self._resolver_origem_restore(componente)
        nome_relativo = _MAPA_RESTORE[componente]
        dst = os.path.join(PASTA_APPDATA, *nome_relativo.split("/"))

        if not src or not os.path.isfile(src):
            try:
                from LOG_.log import log
                log.aviso("GerenciadorAppData", "restaurar_padrao",
                          f"arquivo de fábrica ausente: {src}")
            except Exception:
                pass

            return False

        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            try:
                from LOG_.log import log
                log.ok("GerenciadorAppData", "restaurar_padrao",
                       f"'{componente}' restaurado → {dst}")
            except Exception:
                pass

            return True

        except Exception as e:
            try:
                from LOG_.log import log
                log.erro("GerenciadorAppData", "restaurar_padrao",
                         f"falha ao restaurar '{componente}'", str(e))
            except Exception:
                pass

            return False
