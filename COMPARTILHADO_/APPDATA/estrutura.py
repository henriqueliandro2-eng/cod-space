# 📁 COMPARTILHADO_.APPDATA/estrutura.py
"""
COMPARTILHADO_.APPDATA/estrutura.py

Responsável por garantir que toda a estrutura de pastas e arquivos padrão
do AppData da hen exista antes de qualquer módulo tentar usá-la.

Chamado UMA VEZ na inicialização, via GerenciadorAppData.inicializar().
Usa o parser JSON de CONFIGURA_ apenas dentro da validação, para aceitar os
comentários usados nos arquivos de configuração de fábrica.
"""

import json
import os
import shutil
# ─── Subpastas que devem existir dentro de PASTA_APPDATA ─────────────────────

_SUBPASTAS: list[str] = [
    "_conf_bakup",
    "estado",
    "logs",
    "ia",
    "sac",
    "templates",
    "seguranca",
    "estado_editor",
    "tarefas",
    "autocompletar",
    "temas",          # IMP-04
    "configuracoes",  # JSONs de configuração do usuário (atalhos, perfil, etc.)
    "dicionarios",    # dicionários do corretor ortográfico PT-BR
    "navegador",      # favoritos, histórico, perfil web e cache do navegador
]

# ─── JSONs de configuração a migrar para AppData/configuracoes/ no primeiro uso
# Origem: CONFIGURA_/  →  Destino: AppData/configuracoes/
# Copiados apenas se o arquivo de destino ainda não existir (primeiro uso).

_JSONS_CONFIG: list[str] = [  # IMP-03
    "configurar.json",
    "atalhos.json",
    "autocomplete.json",
    "perfil.json",
    "nucleo.json",
]

# ─── Templates de autocompletar a copiar para AppData no primeiro uso ─────────
# Origem: CONFIGURA_/autocompletar/  →  Destino: AppData/autocompletar/
# Copiados apenas se o arquivo de destino ainda não existir.

_TEMPLATES_AUTOCOMPLETAR: list[str] = [
    "simbolos.json",
    "palavras.txt",
    "emojis.json",
]

# ─── LEIA-ME.txt: explicação em português simples da pasta, pra usuário iniciante
# Criado uma única vez (nunca sobrescreve um LEIA-ME.txt já existente, mesmo
# que o usuário tenha editado ou apagado o conteúdo).

_ARQUIVO_LEIA_ME = "LEIA-ME.txt"

_TEXTO_LEIA_ME = """\
Essa pasta é a "memória" do hen
=================================

Aqui o hen guarda tudo que precisa lembrar entre uma vez que você abre o
programa e a próxima — sem isso, ele "esqueceria" tudo a cada vez que você
fechasse. Você não precisa mexer em nada aqui pra usar o hen no dia a dia;
esse texto é só pra explicar o que é cada coisa, caso você fique curioso.

PASTAS

  configuracoes/
    Suas preferências do hen: atalhos de teclado, tema escolhido, tamanho
    de fonte e outras configurações que você ajustou pelo menu.

  temas/
    As "roupas" visuais do hen — os temas de cores disponíveis pra você
    escolher, incluindo os que já vêm de fábrica e os que você criar.

  estado_editor/
    Guarda, pra cada arquivo que você já abriu, coisas como em que linha o
    cursor estava e o que você tinha marcado ou dobrado — assim, quando
    você reabre o arquivo, ele volta do jeito que você deixou.

  tarefas/
    Suas anotações e tarefas criadas dentro do hen.

  estado/
    Layout da janela, projetos recentes e sessão anterior.

  logs/
    Registros de execução e diagnóstico dos workers.

  ia/
    Perguntas, prompts, provedores e modelos configurados no painel de IA.

  sac/
    Prompts editáveis usados pelo SAC.

  templates/
    Modelos de arquivos e pastas para novos projetos.

  seguranca/
    Credenciais e configurações de integrações, como GitHub.

  autocompletar/
    Listas de palavras, símbolos e emojis que o hen usa pra sugerir
    enquanto você digita.

  _conf_bakup/
    Cópias de segurança automáticas, feitas de vez em quando, pra caso
    algo dê errado e você precise recuperar uma versão anterior.

  dicionarios/
    Dicionários do corretor ortográfico, incluindo o seu vocabulário pessoal.

  navegador/
    Favoritos, histórico, sessão e dados do navegador integrado.

  _venv_hen_/
    Pacotes Python compartilhados instalados pela IDE.

Se algum desses arquivos ou pastas for apagado por acidente, sem problema:
o hen recria tudo automaticamente na próxima vez que for aberto.
"""


def _garantir_dicionarios(
    pasta_appdata: str, pasta_configura: str, criados: list[str]
) -> None:
    """
    Copia pt_BR_basico.txt e tech_whitelist.txt de CONFIGURA_/defaults/dicionarios/
    para AppData/dicionarios/ apenas se ainda não existirem (primeiro uso).
    Garante também a existência de pt_BR_usuario.txt vazio.
    """
    pasta_src = os.path.join(pasta_configura, "defaults", "dicionarios")
    pasta_dst = os.path.join(pasta_appdata, "dicionarios")

    if os.path.isdir(pasta_src):
        for nome in ("pt_BR_basico.txt", "tech_whitelist.txt"):
            src = os.path.join(pasta_src, nome)
            dst = os.path.join(pasta_dst, nome)
            # Sempre sobrescreve os dicionários bundlados — eles são gerenciados
            # pelo app, não pelo usuário. Garante que atualizações cheguem ao
            # AppData sem exigir deleção manual.
            if os.path.isfile(src):
                try:
                    shutil.copy2(src, dst)
                    criados.append(dst)
                except Exception:
                    pass

    # Cria dicionário do usuário vazio se ainda não existe
    usuario = os.path.join(pasta_dst, "pt_BR_usuario.txt")
    if not os.path.isfile(usuario):
        try:
            with open(usuario, "w", encoding="utf-8") as f:
                f.write("# Dicionário pessoal — uma palavra por linha\n")
            criados.append(usuario)
        except Exception:
            pass


def _garantir_leia_me(pasta_appdata: str, criados: list[str]) -> None:
    """Cria LEIA-ME.txt na raiz do AppData, explicando em português simples
    o que é cada pasta/arquivo — pensado pra quem está começando a usar o
    hen. Só cria se ainda não existir (nunca sobrescreve edições do
    usuário). Falha silenciosa."""
    destino = os.path.join(pasta_appdata, _ARQUIVO_LEIA_ME)
    if not os.path.isfile(destino):
        try:
            with open(destino, "w", encoding="utf-8") as f:
                f.write(_TEXTO_LEIA_ME)
            criados.append(destino)
        except Exception:
            pass

# ─── API pública ──────────────────────────────────────────────────────────────

def garantir_estrutura(pasta_appdata: str, pasta_configura: str) -> list[str]:
    """
    Garante a existência de toda a estrutura de diretórios e arquivos padrão
    dentro de *pasta_appdata*.

    Parâmetros
    ----------
    pasta_appdata   : caminho absoluto da instalação ativa no Roaming
    pasta_configura : caminho absoluto para CONFIGURA_/ (raiz do pacote)

    Retorna
    -------
    Lista de paths recém-criados (pastas ou arquivos).
    Lista vazia indica que tudo já existia ou que todas as falhas foram
    silenciadas.
    """
    criados: list[str] = []

    _garantir_pasta(pasta_appdata, criados)

    for sub in _SUBPASTAS:
        _garantir_pasta(os.path.join(pasta_appdata, sub), criados)

    _migrar_arquivos_soltos(pasta_appdata, criados)
    _migrar_pasta_editor_states(pasta_appdata)
    _migrar_pasta_scripts(pasta_appdata)
    _garantir_jsons_configura(pasta_appdata, pasta_configura, criados)       # IMP-03
    _garantir_templates_autocompletar(pasta_appdata, pasta_configura, criados)
    _garantir_temas(pasta_appdata, pasta_configura, criados)                 # IMP-04
    _garantir_ia(pasta_appdata, pasta_configura, criados)                    # defaults opcionais do PainelIA
    _garantir_leia_me(pasta_appdata, criados)                                # LEIA-ME.txt pra usuário iniciante
    _garantir_dicionarios(pasta_appdata, pasta_configura, criados)           # pt_BR_basico.txt + tech_whitelist.txt
    _limpar_legado(pasta_appdata)                                            # compatibilidade: preserva instalações antigas

    return criados

# ─── Helpers internos ─────────────────────────────────────────────────────────

def _arquivo_persistente_valido(caminho: str) -> bool:
    """Aceita somente arquivos existentes, não vazios e JSONs parseáveis."""
    try:
        if not os.path.isfile(caminho) or os.path.getsize(caminho) == 0:
            return False
        nome = os.path.basename(caminho).lower()
        if nome.endswith(".json") or nome.endswith(".json.bak"):
            from CONFIGURA_ import _ler_json

            _ler_json(caminho)
        return True
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return False


def _copiar_sem_sobrescrever(origem: str, destino: str) -> bool:
    """Copia exclusivamente se o destino não existir; nunca remove a origem."""
    if os.path.exists(destino):
        return False
    try:
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(origem, "rb") as entrada, open(destino, "xb") as saida:
            shutil.copyfileobj(entrada, saida)
        shutil.copystat(origem, destino)
        return True
    except (OSError, FileExistsError):
        return False


def _migrar_arquivos_soltos(pasta_appdata: str, criados: list[str]) -> None:
    """Copia os arquivos legados conhecidos, validando-os e preservando origens."""
    arquivos = [
        ("layout.json", "estado/layout.json"),
        ("recentes.json", "estado/recentes.json"),
        ("sessao.json", "estado/sessao.json"),
        ("hen.log", "logs/hen.log"),
        ("hen_workers.log", "logs/hen_workers.log"),
        ("sac_prompts.json", "sac/sac_prompts.json"),
        ("nucleo_prompts.json", "sac/sac_prompts.json"),
        ("templates_projeto.json", "templates/templates_projeto.json"),
        ("tarefas.json", "tarefas/tarefas.json"),
        ("github_config.json", "seguranca/github_config.json"),
        ("configurar.json", "configuracoes/configurar.json"),
        ("atalhos.json", "configuracoes/atalhos.json"),
        ("autocomplete.json", "configuracoes/autocomplete.json"),
        ("perfil.json", "configuracoes/perfil.json"),
        ("nucleo.json", "configuracoes/nucleo.json"),
    ]
    for nome in ("configurar.json", "atalhos.json", "autocomplete.json",
                 "perfil.json", "nucleo.json"):
        arquivos.append((nome + ".bak", "configuracoes/" + nome + ".bak"))

    for relativo_origem, relativo_destino in arquivos:
        origem = os.path.join(pasta_appdata, relativo_origem)
        destino = os.path.join(pasta_appdata, relativo_destino)
        if not _arquivo_persistente_valido(origem) or os.path.exists(destino):
            continue
        if _copiar_sem_sobrescrever(origem, destino):
            if _arquivo_persistente_valido(destino):
                criados.append(destino)

    # O Git antigo guardava o token em Roaming\\hen, fora das raízes sandbox
    # e produção. Só copia para a instalação ativa quando não há destino.
    origem_github_legada = os.path.join(
        os.path.dirname(os.path.abspath(pasta_appdata)),
        "hen",
        "github_config.json",
    )
    destino_github = os.path.join(
        pasta_appdata, "seguranca", "github_config.json"
    )
    if (
        _arquivo_persistente_valido(origem_github_legada)
        and not os.path.exists(destino_github)
        and _copiar_sem_sobrescrever(origem_github_legada, destino_github)
        and _arquivo_persistente_valido(destino_github)
    ):
        criados.append(destino_github)


def _copiar_pasta_legada(origem: str, destino: str) -> None:
    """Mescla uma pasta antiga sem substituir arquivos nem apagar a origem."""
    if not os.path.isdir(origem):
        return
    try:
        shutil.copytree(
            origem,
            destino,
            dirs_exist_ok=True,
            copy_function=_copiar_arquivo_sem_substituir,
        )
    except OSError:
        pass


def _copiar_arquivo_sem_substituir(origem: str, destino: str) -> str:
    """Adaptador para copytree que preserva qualquer destino existente."""
    _copiar_sem_sobrescrever(origem, destino)
    return destino


# ⚠️  except genérico vazio
def _garantir_jsons_configura(pasta_appdata: str, pasta_configura: str, criados: list[str]) -> None:  # IMP-03
    """
    Copia os JSONs de configuração de CONFIGURA_/ para AppData/configuracoes/
    apenas se ainda não existirem no destino. Garante que o primeiro uso tenha
    os valores de fábrica disponíveis em AppData, já agrupados na mesma pasta
    que a aba "Configurações" do menu representa.
    """
    pasta_config = os.path.join(pasta_appdata, "configuracoes")
    for nome in _JSONS_CONFIG:
        src = os.path.join(pasta_configura, nome)
        dst = os.path.join(pasta_config,    nome)
        if _arquivo_persistente_valido(src) and not os.path.isfile(dst):
            if _copiar_sem_sobrescrever(src, dst):
                criados.append(dst)

# ⚠️  except genérico vazio
def _migrar_pasta_editor_states(pasta_appdata: str) -> None:
    """
    Copia AppData/editor_states/ para estado_editor/ sem apagar a origem.
    """
    _old = os.path.join(pasta_appdata, "editor_states")
    _new = os.path.join(pasta_appdata, "estado_editor")
    _copiar_pasta_legada(_old, _new)


def _migrar_pasta_scripts(pasta_appdata: str) -> None:
    """Copia a pasta antiga scripts/ para tarefas/ sem remover a origem."""
    _copiar_pasta_legada(
        os.path.join(pasta_appdata, "scripts"),
        os.path.join(pasta_appdata, "tarefas"),
    )

# ⚠️  except genérico vazio
def _limpar_legado(pasta_appdata: str) -> None:
    """
    Mantida por compatibilidade, mas não remove diretórios automaticamente.

    AppData/default/ é legado, porém seu conteúdo não é inspecionado; uma
    instalação pode conter dados do usuário. A limpeza exige ação explícita.
    """
    return None

# ⚠️  except genérico vazio
def _garantir_ia(
    pasta_appdata: str, pasta_configura: str, criados: list[str]
) -> None:
    """
    Copia os arquivos padrão do PainelIA de CONFIGURA_/defaults/ia/ para AppData/ia/
    apenas se ainda não existirem no destino.

    Arquivos copiados:
      perguntas.json    — 15 perguntas pré-definidas em 3 categorias
      system_prompt.json — prompt de sistema padrão + max_tokens

    Arquivos de provedores e credenciais existentes nunca são substituídos.
    Ao lançar uma atualização com novos defaults, só arquivos ausentes recebem
    a versão de fábrica.
    """
    pasta_src = os.path.join(pasta_configura, "defaults", "ia")
    pasta_dst = os.path.join(pasta_appdata, "ia")

    if not os.path.isdir(pasta_src):
        return

    for nome in ("perguntas.json", "system_prompt.json"):
        src = os.path.join(pasta_src, nome)
        dst = os.path.join(pasta_dst, nome)
        if os.path.isfile(src) and not os.path.isfile(dst):
            try:
                shutil.copy2(src, dst)
                criados.append(dst)
            except Exception:
                pass


# ⚠️  except genérico vazio
def _garantir_temas(pasta_appdata: str, pasta_configura: str, criados: list[str]) -> None:  # IMP-04
    """
    Copia os temas pré-instalados de CONFIGURA_/defaults/temas/ para AppData/temas/
    apenas se ainda não existirem no destino.
    Novos temas baixados pelo usuário ficam em AppData/temas/ e não são tocados.
    """
    pasta_src = os.path.join(pasta_configura, "defaults", "temas")
    pasta_dst = os.path.join(pasta_appdata, "temas")

    if not os.path.isdir(pasta_src):
        return

    for nome in os.listdir(pasta_src):
        if not nome.endswith(".json"):
            continue
        src = os.path.join(pasta_src, nome)
        dst = os.path.join(pasta_dst, nome)
        if os.path.isfile(src) and not os.path.isfile(dst):
            try:
                shutil.copy2(src, dst)
                criados.append(dst)
            except Exception:
                pass

# ⚠️  except genérico vazio
def _garantir_pasta(path: str, criados: list[str]) -> None:
    """Cria *path* (incluindo pais) se não existir. Falha silenciosa."""
    try:
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
            criados.append(path)
    except Exception:
        pass

# ⚠️  except genérico vazio
def _garantir_templates_autocompletar( pasta_appdata: str, pasta_configura: str, criados: list[str], ) -> None:
    """
    Copia os arquivos-template de CONFIGURA_/autocompletar/ para
    AppData/autocompletar/ apenas se ainda não existirem no destino.
    Garante que o usuário já veja os exemplos no primeiro uso.
    """
    origem  = os.path.join(pasta_configura, "autocompletar")
    destino = os.path.join(pasta_appdata,   "autocompletar")

    for nome in _TEMPLATES_AUTOCOMPLETAR:
        src = os.path.join(origem,  nome)
        dst = os.path.join(destino, nome)

        if os.path.isfile(src) and not os.path.isfile(dst):
            try:
                shutil.copy2(src, dst)
                criados.append(dst)
            except Exception:
                pass
