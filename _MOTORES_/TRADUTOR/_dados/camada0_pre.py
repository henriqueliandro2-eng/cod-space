# 📁 _MOTORES_/TRADUTOR/_dados/camada0_pre.py
#
# CAMADA 0 — Pré-processamento
# Roda em DUAS etapas separadas pelo motor:
#
#   Etapa A — normalizar_underscores()       → antes de tudo
#   Etapa B — proteger()                     → depois das Camadas 2 e 1,
#                                              antes da Camada 3
#
# RESPONSABILIDADES:
#   1. Normalizar underscores isolados  (no_such_file → no such file)
#   2. Proteger conteúdo entre aspas    ('config.json' não vira 'configuração.json')
#   3. Proteger caminhos de arquivo     (C:\Users\foo não é traduzido)
#   4. Proteger versões e números       (3.11.2, v2.0.1 não são alterados)
#   5. Proteger nomes de pacotes pip    (requests-2.28.0 não vira requisições)
#   6. Proteger linhas de código        (código do usuário no traceback não é traduzido)
#   7. Proteger assinaturas, tipos e identificadores conforme o contexto
#
# A Camada 4 restaura TUDO que foi protegido aqui.

import re
# ── Tokens invisíveis ─────────────────────────────────────────────────────────
# Cada tipo usa um prefixo diferente para facilitar debug e restauração seletiva.
# O caractere \x00 não ocorre em nenhuma mensagem de erro real.

_TOKEN_ASPAS   = "\x00A{i}\x00"   # conteúdo entre aspas
_TOKEN_CAMINHO = "\x00C{i}\x00"   # caminhos de arquivo
_TOKEN_VERSAO  = "\x00V{i}\x00"   # versões numéricas
_TOKEN_PACOTE  = "\x00P{i}\x00"   # nomes de pacotes pip
_TOKEN_LINHA   = "\x00L{i}\x00"   # linhas de código do usuário
_TOKEN_TECNICO = "\x00T{i}\x00"   # flags, refs Git, hashes e URLs

# ── Padrões de detecção ───────────────────────────────────────────────────────

# Caminhos Windows e Unix
_RE_CAMINHO_WIN  = re.compile(
    r'[A-Za-z]:[\\/](?:[^\s\n\r"\'<>|?*]+[\\/])*[^\s\n\r"\'<>|?*]*'
)
_RE_CAMINHO_UNIX = re.compile(
    r'(?<!\w)/(?:[^\s\n\r"\'<>|?*]+/)*[^\s\n\r"\'<>|?*]+'
)
_RE_URL = re.compile(r"(?:https?://|git@)[^\s\n\r\"'<>]+", re.IGNORECASE)

# Versões semânticas: 3.11.2, v2.0.1, 1.0.0a1, 2.28.0
_RE_VERSAO = re.compile(
    r'\bv?(\d+\.\d+(?:\.\d+)*(?:[a-zA-Z]\d*)?)\b'
)

# Pacotes pip com versão ou especificador: requests-2.28.0, numpy>=1.21
_PACOTES_PIP: frozenset[str] = frozenset({
    "requests", "flask", "django", "fastapi", "uvicorn", "starlette",
    "numpy", "pandas", "scipy", "matplotlib", "seaborn", "plotly",
    "pillow", "pil", "opencv", "cv2", "imageio", "skimage",
    "sqlalchemy", "pymongo", "psycopg2", "pymysql", "aiomysql",
    "aiosqlite", "motor", "tortoise",
    "pytest", "unittest", "coverage", "hypothesis", "faker",
    "black", "flake8", "pylint", "mypy", "ruff", "isort", "autopep8",
    "pyside6", "pyqt6", "pyqt5", "tkinter", "wxpython", "kivy",
    "jedi", "rope", "parso", "pylsp", "pyflakes",
    "cryptography", "paramiko", "httpx", "aiohttp", "websockets",
    "celery", "redis", "kafka", "pika", "kombu",
    "boto3", "botocore", "azure", "google-cloud", "firebase-admin",
    "rich", "click", "typer", "argparse", "docopt",
    "pydantic", "marshmallow", "attrs", "dataclasses",
    "setuptools", "pip", "wheel", "twine", "build", "flit",
    "jupyter", "ipython", "notebook", "jupyterlab",
    "torch", "torchvision", "tensorflow", "keras",
    "sklearn", "scikit-learn", "xgboost", "lightgbm",
    "transformers", "diffusers", "tokenizers", "datasets",
    "yaml", "toml", "dotenv", "decouple", "environs",
    "arrow", "pendulum", "dateutil", "pytz",
    "lxml", "beautifulsoup4", "bs4", "scrapy", "selenium",
    "tqdm", "loguru", "structlog",
    "alembic", "peewee", "ponyorm",
    "grpc", "protobuf", "thrift",
    "watchdog", "schedule", "apscheduler",
    "multiprocessing", "threading", "concurrent",
    "pathlib", "glob", "shutil",
})

_RE_PACOTE = re.compile(
    r'(?<![\'"\w])(' +
    '|'.join(re.escape(p) for p in sorted(_PACOTES_PIP, key=len, reverse=True)) +
    r')(?:[=\-~><!\^][^\s,\)\'\"]+)?(?![\'"\w])',
    re.IGNORECASE,
)

# Linhas de código do usuário dentro do traceback
# São as linhas com 4+ espaços de indentação que NÃO começam com "File" ou "^"
_RE_LINHA_CODIGO = re.compile(
    r'^( {4,}|\t+)(?!File |[~^])(.+)$',
    re.MULTILINE,
)

_RE_OPCAO_LONGA = re.compile(r"(?<![\w-])--[A-Za-z0-9][A-Za-z0-9_-]*")
_RE_OPCAO_CURTA = re.compile(r"(?<![\w-])-[A-Za-z0-9]+(?=$|[\s=,])")
_RE_TIPO_PYTHON = re.compile(
    r"\b(?:int|str|float|bool|list|dict|tuple|set|bytes|None|Any|Optional|Union|Callable|NoneType)\b"
)
_RE_CODIGO_LINT = re.compile(r"(?<![A-Za-z0-9_])[A-Z]{1,5}\d{2,4}(?![A-Za-z0-9_])")
_RE_ASSINATURA_DEF = re.compile(
    r"(?:async[ \t]+)?def[ \t]+[A-Za-z_]\w*[^\r\n]*"
)
_RE_TRECHO_BACKTICK = re.compile(r"(`+)[^`\r\n]*\1")
_RE_VARIAVEL_AMBIENTE = re.compile(r"\$env:[A-Za-z_][A-Za-z0-9_]*", re.IGNORECASE)
_RE_VARIAVEL_SHELL = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*")
_RE_CAMINHO_RELATIVO = re.compile(
    r"(?<![\w.:])[A-Za-z0-9_.-]+(?:[\\/][A-Za-z0-9_.-]+)+"
)
_RE_NOME_ARQUIVO_EXECUTAVEL = re.compile(
    r"(?<![\w./\\-])[A-Za-z0-9_.-]+\.(?:spec|exe|py)\b",
    re.IGNORECASE,
)
_RE_PROMPT_SHELL = re.compile(
    r"^(?:[ \t]*PS[ \t]+[^>\r\n]*>|[ \t]*[A-Za-z]:[\\/][^>\r\n]*>"
    r"|[ \t]*\$[ \t]*|[ \t]*(?:>>>|\.\.\.)\s*).*$",
    re.IGNORECASE,
)
_RE_LINHA_DIFF_GIT = re.compile(
    r"(?m)^(?:diff --git\b[^\r\n]*|index [0-9a-f. ]+[^\r\n]*"
    r"|---[^\r\n]*|\+\+\+[^\r\n]*|@@[^\r\n]*@@[^\r\n]*"
    r"|[+-][^\r\n]*)$"
)
_RE_REF_GIT = re.compile(
    r"(?<![A-Za-z0-9_])(?:FETCH_HEAD|MERGE_HEAD|ORIG_HEAD|HEAD)"
    r"(?![A-Za-z0-9_])"
)
_RE_REF_REMOTA = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:origin|upstream)/"
    r"[A-Za-z0-9][A-Za-z0-9._/-]*",
    re.IGNORECASE,
)
_RE_REF_QUALIFICADA = re.compile(
    r"(?<![A-Za-z0-9_./-])refs/[A-Za-z0-9._/-]+",
    re.IGNORECASE,
)
_RE_HASH_GIT = re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{7,40}(?![0-9A-Fa-f])")
_RE_NOME_BRANCH = re.compile(
    r"(?i)(\b(?:branch|on branch|to branch)\s+)(main|master)\b"
)
_RE_LISTA_BRANCH = re.compile(r"(?im)^(\s*[*]\s*)(main|master)\s*$")
_RE_LISTA_BRANCH_GIT = re.compile(
    r"(?m)^(\s*[*]\s*)([A-Za-z0-9][A-Za-z0-9._/-]*)\s*$"
)
_CONTEXTOS_CLI = frozenset({
    "EDITOR", "TERMINAL_RUN", "TERMINAL_SHELL", "GIT", "EXECUTAVEL",
    "GITS", "GITHUB", "AMBIENTE_PYTHON", "TERMINAIS",
})

# ── Cofre global da sessão de tradução ────────────────────────────────────────
# Cada chamada a proteger() cria um cofre novo e independente.

class _Cofre:
    """Armazena todos os tokens gerados numa única tradução."""
    __slots__ = ("_dados", "_contador")

    def __init__(self):
        self._dados: dict[str, str] = {}
        self._contador = 0

    def _gerar(self, template: str, valor: str) -> str:
        token = template.format(i=self._contador)
        self._dados[token] = valor
        self._contador += 1

        return token

    def token_aspas(self, valor: str) -> str:

        return self._gerar(_TOKEN_ASPAS, valor)

    def token_caminho(self, valor: str) -> str:

        return self._gerar(_TOKEN_CAMINHO, valor)

    def token_versao(self, valor: str) -> str:

        return self._gerar(_TOKEN_VERSAO, valor)

    def token_pacote(self, valor: str) -> str:

        return self._gerar(_TOKEN_PACOTE, valor)

    def token_linha(self, valor: str) -> str:

        return self._gerar(_TOKEN_LINHA, valor)

    def token_tecnico(self, valor: str) -> str:

        return self._gerar(_TOKEN_TECNICO, valor)

    def restaurar(self, texto: str) -> str:
        for token, valor in self._dados.items():
            texto = texto.replace(token, valor)

        return texto

    @property
    def dados(self) -> dict:

        return dict(self._dados)

# ── Etapa A — roda antes de tudo ─────────────────────────────────────────────

def normalizar_underscores(texto: str) -> str:
    """
    Converte underscores isolados em espaços.

    Preserva:
        - underscores dentro de identificadores  (win_amd64, __init__, file_name)
        - underscores duplos                     (__init__ → intocado)
        - underscores dentro de aspas            (já protegidos antes)

    Converte:
        - underscores ISOLADOS (sem letra/dígito/_ em nenhum dos lados)
          Exemplo: "erro _ grave" → "erro   grave"

    Nota: underscores em nomes de pacote/arquivo (win_amd64.whl, no_such_file)
    NÃO são convertidos aqui. Variantes com underscore de mensagens do OS são
    tratadas explicitamente na Camada 1.

    Exemplo:
        'a _ b'     → 'a   b'   (underscore isolado)
        '__init__'  → '__init__' (preservado)
        'win_amd64' → 'win_amd64' (preservado — nome de pacote)
    """

    # Mantém conservador: só converte underscores sem caractere de palavra em nenhum lado
    return re.sub(r'(?<!\w)_(?!\w)', ' ', texto)

# ── Etapa B — roda antes da Camada 3 ─────────────────────────────────────────

# ⚠️  função grande (62 linhas)
def proteger(
    texto: str,
    contexto: str | None = None,
) -> tuple[str, _Cofre]:
    """
    Protege valores do usuário e identificadores técnicos antes do fallback.

    Classes de exceção ficam disponíveis para tradução; nomes dentro de
    strings, código, assinaturas, caminhos, flags e refs ficam no Cofre.

    Retorna (texto_com_tokens, cofre).
    O cofre é passado para camada4_pos.restaurar().
    """
    cofre = _Cofre()

    # Aspas e trechos de código inline têm precedência sobre todos os padrões.
    texto = re.sub(
        r"'[^'\n]*'",
        lambda m: cofre.token_aspas(m.group(0)), texto,
    )
    # 1b. Aspas duplas
    texto = re.sub(
        r'"[^"\n]*"',
        lambda m: cofre.token_aspas(m.group(0)), texto,
    )
    texto = _RE_TRECHO_BACKTICK.sub(
        lambda m: cofre.token_aspas(m.group(0)), texto
    )

    # URLs fora de aspas devem ser protegidas antes do detector de caminhos.
    texto = _RE_URL.sub(lambda m: cofre.token_tecnico(m.group(0)), texto)

    contexto_normalizado = (contexto or "").replace("\\", "/").strip().upper()
    cli_contexto = any(
        contexto_normalizado == nome
        or contexto_normalizado.startswith(nome + "/")
        or contexto_normalizado.startswith(nome + ":")
        for nome in _CONTEXTOS_CLI
    )
    contexto_editor = (
        contexto_normalizado == "EDITOR"
        or contexto_normalizado.startswith("EDITOR/")
    )
    contexto_shell = (
        contexto_normalizado == "TERMINAL_SHELL"
        or contexto_normalizado.startswith("TERMINAL_SHELL/")
    )
    contexto_git = (
        contexto_normalizado == "GIT"
        or contexto_normalizado.startswith("GIT/")
    )
    contexto_executavel = (
        contexto_normalizado == "EXECUTAVEL"
        or contexto_normalizado.startswith("EXECUTAVEL/")
    )

    if contexto_shell:
        texto = _RE_PROMPT_SHELL.sub(
            lambda m: cofre.token_linha(m.group(0)), texto
        )

    def _proteger_branch_padrao(match: re.Match) -> str:
        prefixo, branch = match.groups()
        return prefixo + cofre.token_tecnico(branch)

    if contexto_git:
        texto = _RE_LINHA_DIFF_GIT.sub(
            lambda m: cofre.token_linha(m.group(0)), texto
        )

    # Caminhos Windows fora de aspas.
    texto = _RE_CAMINHO_WIN.sub(
        lambda m: cofre.token_caminho(m.group(0)), texto
    )

    # Caminhos Unix fora de aspas.
    texto = _RE_CAMINHO_UNIX.sub(
        lambda m: cofre.token_caminho(m.group(0)), texto
    )
    texto = _RE_CAMINHO_RELATIVO.sub(
        lambda m: cofre.token_caminho(m.group(0)), texto
    )

    # Linhas de código indentadas no traceback.
    texto = _RE_LINHA_CODIGO.sub(
        lambda m: cofre.token_linha(m.group(0)), texto
    )

    if contexto_editor:
        texto = _RE_ASSINATURA_DEF.sub(
            lambda m: cofre.token_linha(m.group(0)), texto
        )
        texto = _RE_CODIGO_LINT.sub(
            lambda m: cofre.token_tecnico(m.group(0)), texto
        )

    texto = _RE_TIPO_PYTHON.sub(
        lambda m: cofre.token_tecnico(m.group(0)), texto
    )

    if contexto_shell:
        for padrao in (_RE_VARIAVEL_AMBIENTE, _RE_VARIAVEL_SHELL):
            texto = padrao.sub(
                lambda m: cofre.token_tecnico(m.group(0)), texto
            )

    if contexto_executavel:
        texto = _RE_NOME_ARQUIVO_EXECUTAVEL.sub(
            lambda m: cofre.token_caminho(m.group(0)), texto
        )

    # Flags longas são identificadores em qualquer contexto técnico.
    texto = _RE_OPCAO_LONGA.sub(
        lambda m: cofre.token_tecnico(m.group(0)), texto
    )

    if cli_contexto:
        texto = _RE_OPCAO_CURTA.sub(
            lambda m: cofre.token_tecnico(m.group(0)), texto
        )

    # Refs e hashes não devem ser alterados por palavras isoladas em C3.
    for padrao in (
        _RE_REF_GIT,
        _RE_REF_REMOTA,
        _RE_REF_QUALIFICADA,
        _RE_HASH_GIT,
    ):
        texto = padrao.sub(
            lambda m: cofre.token_tecnico(m.group(0)), texto
        )

    if contexto_git:
        padrao_branch = re.compile(
            r"(?i)(\b(?:on branch|branch|to branch|ramificação)\s+)"
            r"(['\"]?)([A-Za-z0-9][A-Za-z0-9._/-]*)(['\"]?)"
        )

        def _proteger_branch(match: re.Match) -> str:
            prefixo, abre, branch, fecha = match.groups()
            return prefixo + abre + cofre.token_tecnico(branch) + fecha

        texto = padrao_branch.sub(_proteger_branch, texto)
        texto = _RE_LISTA_BRANCH_GIT.sub(_proteger_branch_padrao, texto)

    texto = _RE_NOME_BRANCH.sub(_proteger_branch_padrao, texto)
    texto = _RE_LISTA_BRANCH.sub(_proteger_branch_padrao, texto)
    if cli_contexto and texto.strip().casefold() in {"main", "master"}:
        original = texto.strip()
        texto = texto.replace(original, cofre.token_tecnico(original))

    # 6. Pacotes pip sem aspas (antes da versão para pegar requests-2.28.0 inteiro)
    texto = _RE_PACOTE.sub(
        lambda m: cofre.token_pacote(m.group(0)), texto
    )

    # 7. Versões numéricas soltas
    texto = _RE_VERSAO.sub(
        lambda m: cofre.token_versao(m.group(0)), texto
    )

    return texto, cofre
