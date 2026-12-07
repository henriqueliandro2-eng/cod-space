# _MOTORES_/SAC/formatar_codigo.py
import ast
from collections import Counter
import os
from pathlib import Path
import re
# ─────────────────────────────────────────────────────
# Leitura das configurações do SAC (a camada de configuração mantém alias legado).
# Fallbacks garantem funcionamento sem o arquivo
# ─────────────────────────────────────────────────────

def _cfg_formatar(chave: str, fallback):
    try:
        from .configuracao import sac_config_global

        return sac_config_global().obter("formatar", chave, fallback)

    except Exception:

        return fallback

def _ignorados_fixos() -> set[str]:

    return set(_cfg_formatar("pastas_fixas_ignorar", [

        ".venv", ".git", "__pycache__", ".idea",
        "venv", "env", ".nox", ".tox", ".zed",
        "node_modules", ".mypy_cache", ".pytest_cache", ".hen", ".hen",
    ]))

def _pastas_nao() -> set[str]:
    ignorados = _ignorados_fixos()
    ignorados |= set(_cfg_formatar("pastas_ignorar",   []))
    ignorados |= set(_cfg_formatar("arquivos_ignorar", []))

    return ignorados

def _palavras_pulo_linha() -> tuple[str, ...]:

    return tuple(_cfg_formatar("palavras_pulo_linha", ["return", "raise", "yield"]))

def _stdlib_modulos() -> set[str]:

    return set(_cfg_formatar("stdlib_modulos", []))

def _prefixos_locais() -> tuple[str, ...]:

    return tuple(_cfg_formatar("prefixos_modulos_locais", ["_", "APP"]))

def _limite_linhas() -> int:
    try:
        from .configuracao import sac_config_global

        return int(sac_config_global().obter("diagnostico", "limite_linhas_funcao", 50))

    except Exception:

        return 50

# ─────────────────────────────────────────────────────
# Etapa 0: inserir nome do arquivo no topo
# ─────────────────────────────────────────────────────

_EXTENSOES_COMENTARIO_HASHTAG = {
    ".py", ".pyi", ".txt", ".sh", ".bash", ".zsh", ".fish",
    ".csh", ".tcsh", ".ksh", ".perl", ".pm", ".rb", ".r",
    ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".properties", ".env", ".tf",
    ".tfvars", ".hcl", ".nix", ".jl", ".ps1", ".psm1", ".psd1",
    ".awk", ".mk", ".mak", ".ex", ".exs", ".service", ".desktop",
}
_NOMES_COMENTARIO_HASHTAG = {
    ".env", ".gitignore", ".dockerignore", ".npmrc", ".editorconfig",
    ".gitattributes", ".gitmodules", "dockerfile", "containerfile",
    "makefile", "gemfile", "rakefile", "justfile", "pkgbuild",
}
_RE_COOKIE_CODIFICACAO = re.compile(
    r"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+"
)


def _aceita_comentario_hashtag(caminho: str) -> bool:
    nome = caminho.replace("\\", "/").rsplit("/", 1)[-1].lower()

    return (
        Path(nome).suffix.lower() in _EXTENSOES_COMENTARIO_HASHTAG
        or nome in _NOMES_COMENTARIO_HASHTAG
    )


def _eh_cabecalho_arquivo(linha: str) -> bool:
    """Reconhece cabeçalhos do SAC em nomes de arquivo com comentário #."""
    if not linha.startswith("# "):

        return False

    valor = linha[2:].strip()
    if valor.startswith("📁 "):
        caminho = valor[2:].strip().replace("\\", "/")

        return "/" in caminho and _aceita_comentario_hashtag(caminho)

    return (
        not any(caractere.isspace() for caractere in valor)
        and _aceita_comentario_hashtag(valor)
    )


def _linha_cookie_codificacao(linha: str) -> bool:
    return _RE_COOKIE_CODIFICACAO.match(linha.rstrip("\r\n")) is not None


def _indice_cabecalho(linhas: list[str]) -> int:
    """Mantém shebangs e cookies de codificação nas posições exigidas."""
    if (
        len(linhas) > 1
        and _eh_cabecalho_arquivo(linhas[0].rstrip("\r\n"))
        and linhas[1].startswith("#!")
    ):
        linhas[0], linhas[1] = linhas[1], linhas[0]

    if (
        len(linhas) > 2
        and linhas[0].startswith("#!")
        and _eh_cabecalho_arquivo(linhas[1].rstrip("\r\n"))
        and _linha_cookie_codificacao(linhas[2])
    ):
        linhas[1], linhas[2] = linhas[2], linhas[1]

    cookies = [
        indice
        for indice, linha in enumerate(linhas[:2])
        if _linha_cookie_codificacao(linha)
    ]
    if cookies:
        indice_cookie = cookies[-1]
        if indice_cookie == 1:

            return (
                0
                if _eh_cabecalho_arquivo(linhas[0].rstrip("\r\n"))
                else 2
            )

        return indice_cookie + 1

    return 1 if linhas and linhas[0].startswith("#!") else 0


def _inserir_nome_no_topo(
    path: Path, raiz: Path, *, estrito: bool = False
) -> bool:
    """
    # arquivo.py          ← RAIZ (sem emoji)
    # 📁 pasta/arquivo.py ← COM PASTA (com emoji)
    """
    try:
        conteudo = path.read_bytes()
        bom = b"\xef\xbb\xbf" if conteudo.startswith(b"\xef\xbb\xbf") else b""
        texto = conteudo[len(bom):].decode("utf-8")
    except Exception:
        if estrito:
            raise

        return False

    caminho_relativo = path.relative_to(raiz)
    nome_completo = str(caminho_relativo).replace("\\", "/")

    quebra_linha = "\r\n" if "\r\n" in texto else "\n"

    if caminho_relativo.parent == Path("."):
        comentario = f"# {path.name}{quebra_linha}"
    else:
        comentario = f"# 📁 {nome_completo}{quebra_linha}"

    linhas = texto.splitlines(keepends=True)
    indice = _indice_cabecalho(linhas)
    esperado = comentario.rstrip("\r\n")
    if indice < len(linhas):
        atual = linhas[indice].rstrip("\r\n")
        if atual == esperado:
            resultado = "".join(linhas)
        elif _eh_cabecalho_arquivo(atual):
            linhas[indice] = comentario
            resultado = "".join(linhas)
        else:
            linhas.insert(indice, comentario)
            resultado = "".join(linhas)
    else:
        linhas.insert(indice, comentario)
        resultado = "".join(linhas)

    if resultado == texto:

        return False

    path.write_bytes(bom + resultado.encode("utf-8"))

    return True


def _listar_arquivos_python(
    raiz: Path, *, incluir_formatar_codigo: bool = False
) -> list[Path]:
    """Lista os arquivos Python processados pelo formatador completo."""
    ignorados = _pastas_nao()
    nome_este_script = Path(__file__).name
    arquivos: list[Path] = []

    for root, dirs, files in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in ignorados]

        for file in files:
            if (
                file.endswith(".py")
                and (incluir_formatar_codigo or file != nome_este_script)
                and file not in ignorados
            ):
                arquivos.append(Path(root) / file)

    return arquivos


def _listar_arquivos_com_cabecalho_hashtag(raiz: Path) -> list[Path]:
    """Lista formatos conhecidos em que # inicia um comentário."""
    ignorados = _pastas_nao()
    arquivos: list[Path] = []

    for root, dirs, files in os.walk(raiz):
        dirs[:] = [diretorio for diretorio in dirs if diretorio not in ignorados]
        for nome in files:
            if nome in ignorados:
                continue

            path = Path(root) / nome
            if _aceita_comentario_hashtag(path.name):
                arquivos.append(path)

    return arquivos


def atualizar_cabecalhos(projeto_path: Path) -> tuple[int, int, list[str]]:
    """Atualiza .py, .txt e outros formatos conhecidos com comentários #."""
    raiz = Path(projeto_path)
    if not raiz.is_dir():
        raise NotADirectoryError(f"Projeto não encontrado: {raiz}")

    arquivos = _listar_arquivos_com_cabecalho_hashtag(raiz)
    atualizados = 0
    erros: list[str] = []

    for path in arquivos:
        try:
            if _inserir_nome_no_topo(path, raiz, estrito=True):
                atualizados += 1
        except Exception as exc:
            erros.append(f"{path.relative_to(raiz)}: {exc}")

    return len(arquivos), atualizados, erros

# ─────────────────────────────────────────────────────
# Etapa 1: normalizar cabeçalhos multi-linha
# ─────────────────────────────────────────────────────

def _normalizar_cabecalhos_arquivo(path: Path) -> bool:
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception:

        return False

    linhas = source.splitlines(keepends=True)
    nos = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body:
                inicio = node.lineno - 1
                fim = node.body[0].lineno - 1

                if fim - inicio > 1:
                    nos.append((inicio, fim))

    if not nos:

        return False

    nos.sort(key=lambda x: x[0], reverse=True)

    for inicio, fim in nos:
        trecho = linhas[inicio:fim]

        primeira = trecho[0] if trecho else ""
        indent = len(primeira) - len(primeira.lstrip())
        indent_str = primeira[:indent]

        linha_unica = " ".join(l.strip() for l in trecho if l.strip())
        linha_unica = indent_str + re.sub(r"\s+", " ", linha_unica).rstrip() + "\n"
        linhas[inicio:fim] = [linha_unica]

    novo = "".join(linhas)

    if novo != source:
        path.write_text(novo, encoding="utf-8")

        return True

    return False

# ─────────────────────────────────────────────────────
# Etapa 2: compactação visual inteligente
# ─────────────────────────────────────────────────────

def _compactar_layout_inteligente(path: Path) -> bool:
    try:
        texto = path.read_text(encoding="utf-8")
    except Exception:

        return False

    original = texto
    linhas = texto.splitlines()
    novas = []
    palavras = _palavras_pulo_linha()

    def eh_vazia(l):

        return not l.strip()

    def eh_palavra_antes(s):

        return any(

            s == kw or s.startswith(kw + " ") or s.startswith(kw + "(")
            for kw in palavras
        )

    def eh_palavra_depois(s):

        return any(

            s == kw or s.startswith(kw + " ") or s.startswith(kw + "(")
            for kw in palavras
        )

    i = 0

    while i < len(linhas):
        linha = linhas[i].rstrip()
        strip = linha.strip()

        anterior = linhas[i - 1].strip() if i > 0 else ""
        proxima = linhas[i + 1].strip() if i + 1 < len(linhas) else ""

        if eh_vazia(linha):
            qtd = 1

            while i + qtd < len(linhas) and eh_vazia(linhas[i + qtd]):
                qtd += 1

            anterior_funcao = anterior.startswith((
                "def ", "async def ", "class ", "@",
                "import ", "from "
            ))

            proxima_funcao = proxima.startswith((
                "def ", "async def ", "class ", "@",
                "import ", "from "
            ))

            dentro_classe = (
                anterior.startswith(("def ", "async def "))
                and linhas[i - 1].startswith("    ")
            ) or (
                proxima.startswith(("def ", "async def "))
                and i + 1 < len(linhas)
                and linhas[i + 1].startswith("    ")
            )

            comentario_secao = "────" in anterior or "────" in proxima

            if anterior_funcao or proxima_funcao:
                novas.append("")
                novas.append("")
            elif dentro_classe:
                novas.append("")
            elif comentario_secao:
                novas.append("")
            else:
                novas.append("")

            i += qtd
            continue

        if strip.startswith(("import ", "from ")):
            novas.append(linha)

            j = i + 1

            while j < len(linhas):
                prox = linhas[j].strip()

                if not prox:
                    j += 1
                    continue

                if prox.startswith(("import ", "from ")):
                    novas.append(linhas[j].rstrip())
                    j += 1
                    continue

                break

            if j < len(linhas):
                prox_real = linhas[j].strip()

                if prox_real.startswith(("def ", "async def ", "class ")):
                    novas.append("")

            i = j
            continue

        if strip.startswith(("def ", "async def ", "class ")):
            novas.append(linha)

            j = i + 1

            while j < len(linhas) and eh_vazia(linhas[j]):
                j += 1

            i = j
            continue

        if eh_palavra_antes(strip) and novas and novas[-1] != "":
            novas.append("")

        novas.append(linha)

        if eh_palavra_depois(strip) and proxima and not eh_vazia(proxima):
            novas.append("")

        i += 1

    texto_final = "\n".join(novas)
    texto_final = re.sub(r"\n{3,}", "\n\n", texto_final)
    texto_final = re.sub(r"[ \t]+\n", "\n", texto_final)
    texto_final = texto_final.rstrip() + "\n"

    if texto_final != original:
        path.write_text(texto_final, encoding="utf-8")

        return True

    return False

# ─────────────────────────────────────────────────────
# Etapa 3: análise de código
# ─────────────────────────────────────────────────────

def _tem_except_generico_vazio(node) -> bool:
    for sub in ast.walk(node):
        if not isinstance(sub, ast.ExceptHandler):
            continue

        generico = sub.type is None or (
            isinstance(sub.type, ast.Name)
            and sub.type.id in ("Exception", "BaseException")
        )

        if not generico:
            continue

        vazio = all(
            isinstance(s, ast.Pass)
            or (
                isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                and s.value.value is ...
            )
            or (
                isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Call)
                and isinstance(s.value.func, ast.Name)
                and s.value.func.id == "print"
            )
            for s in sub.body
        )

        if vazio:

            return True

    return False

def _tem_return_com_valor(node) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Return) and sub.value is not None:

            return True

    return False

def _retorno_anotado_nao_none(node) -> bool:
    ret = node.returns

    if ret is None:

        return False

    if isinstance(ret, ast.Constant) and ret.value is None:

        return False

    if isinstance(ret, ast.Name) and ret.id == "None":

        return False

    return True

def _params_str_com_default(node) -> list[tuple[str, str]]:
    resultado = []

    n = len(node.args.defaults)

    pares = list(zip(
        node.args.args[-n:] if n else [],
        node.args.defaults
    ))

    pares += [
        (a, d)
        for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults)
        if d is not None
    ]

    for arg, default in pares:
        if not isinstance(default, ast.Constant):
            continue

        if not isinstance(default.value, str):
            continue

        if not default.value:
            continue

        tipo = arg.annotation

        if tipo is None or (
            isinstance(tipo, ast.Name)
            and tipo.id == "str"
        ):
            resultado.append((arg.arg, default.value))

    return resultado

def _analisar_funcao(node) -> tuple[list[str], list[tuple[str, str]]]:
    avisos = []

    tamanho = node.end_lineno - node.lineno + 1

    if tamanho > _limite_linhas():
        avisos.append(f"função grande ({tamanho} linhas)")

    if _tem_except_generico_vazio(node):
        avisos.append("except genérico vazio")

    if _retorno_anotado_nao_none(node) and not _tem_return_com_valor(node):
        avisos.append("sem return explícito")

    params_lit = _params_str_com_default(node)

    return avisos, params_lit

def _processar_avisos_arquivo(path: Path) -> int:
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception:

        return 0

    nos = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            avisos, params_lit = _analisar_funcao(node)

            if avisos or params_lit:
                nos.append((node, avisos, params_lit))

    if not nos:

        return 0

    linhas = source.splitlines(keepends=True)

    nos.sort(key=lambda x: x[0].lineno, reverse=True)

    for node, avisos, params_lit in nos:
        idx = node.lineno - 1

        while idx > 0 and linhas[idx - 1].strip().startswith(("# ⚠️", "# 💡")):
            linhas.pop(idx - 1)
            idx -= 1

        indent = re.match(r"^(\s*)", linhas[idx]).group(1)

        comentarios = []

        if avisos:
            comentarios.append(f"# ⚠️  {' | '.join(avisos)}")

        for nome, valor in params_lit:
            comentarios.append(
                f'# 💡 {nome}_opc = Literal["{valor}"] ← defina os valores válidos'
            )

        for c in reversed(comentarios):
            linhas.insert(idx, indent + c + "\n")

    path.write_text("".join(linhas), encoding="utf-8")

    return len(nos)

# ─────────────────────────────────────────────────────
# Etapa 4: strings repetidas
# ─────────────────────────────────────────────────────

def _coletar_strings(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:

        return []

    return [

        node.value.strip()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and len(node.value.strip()) > 4
    ]

def _detectar_strings_repetidas(arquivos: list[Path], minimo: int = 3) -> list[tuple[str, int]]:
    counter: Counter = Counter()

    for path in arquivos:
        counter.update(_coletar_strings(path))

    return [

        (s, n)
        for s, n in counter.most_common(30)
        if n >= minimo
    ]

# ─────────────────────────────────────────────────────
# Etapa 5: remover imports não utilizados
# ─────────────────────────────────────────────────────

def _nomes_usados_no_arquivo(tree: ast.Module) -> set[str]:
    usados: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            usados.add(node.id)
        elif isinstance(node, ast.Attribute):
            n = node
            while isinstance(n, ast.Attribute):
                n = n.value
            if isinstance(n, ast.Name):
                usados.add(n.id)

    return usados

def _remover_imports_nao_usados(path: Path) -> int:
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception:

        return 0

    usados = _nomes_usados_no_arquivo(tree)

    linhas_remover: set[int] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            todos_nao_usados = all(
                (alias.asname if alias.asname else alias.name.split(".")[0]) not in usados
                for alias in node.names
            )

            if todos_nao_usados:
                for ln in range(node.lineno, node.end_lineno + 1):
                    linhas_remover.add(ln)

        elif isinstance(node, ast.ImportFrom):
            if any(a.name == "*" for a in node.names):
                continue

            todos_nao_usados = all(
                (alias.asname if alias.asname else alias.name) not in usados
                for alias in node.names
            )

            if todos_nao_usados:
                for ln in range(node.lineno, node.end_lineno + 1):
                    linhas_remover.add(ln)

    if not linhas_remover:

        return 0

    linhas = source.splitlines(keepends=True)
    novas = [
        l for i, l in enumerate(linhas, start=1)
        if i not in linhas_remover
    ]

    path.write_text("".join(novas), encoding="utf-8")

    return len(linhas_remover)

# ─────────────────────────────────────────────────────
# Etapa 6: ordenar imports
# ─────────────────────────────────────────────────────

def _coletar_unidades_import(linhas: list[str], inicio: int, fim: int) -> list[list[str]]:
    """Coleta imports como unidades — respeita continuações com \\."""
    unidades: list[list[str]] = []
    i = inicio

    while i < fim:
        linha = linhas[i]
        strip = linha.strip()

        if not strip or strip.startswith("#"):
            i += 1
            continue

        if not strip.startswith(("import ", "from ")):
            i += 1
            continue

        unidade = [linha]

        while linha.rstrip().endswith("\\") and i + 1 < fim:
            i += 1
            linha = linhas[i]
            unidade.append(linha)

        unidades.append(unidade)
        i += 1

    return unidades

def _modulo_raiz_import(unidade: list[str]) -> str:
    primeira = unidade[0].strip()

    if primeira.startswith("from "):

        return primeira.split()[1].split(".")[0]

    if primeira.startswith("import "):

        return primeira.split()[1].split(".")[0]

    return ""

def _grupo_import(unidade: list[str]) -> int:
    modulo = _modulo_raiz_import(unidade)

    if modulo in _stdlib_modulos():

        return 0

    if any(modulo.startswith(p) for p in _prefixos_locais()):

        return 2

    return 1

def _ordenar_imports_arquivo(path: Path) -> bool:
    try:
        source = path.read_text(encoding="utf-8")
    except Exception:

        return False

    linhas = source.splitlines(keepends=True)
    n = len(linhas)

    inicio = 0

    while inicio < n:
        s = linhas[inicio].strip()

        if not s or s.startswith("#"):
            inicio += 1
            continue

        if s.startswith(("import ", "from ")):
            break

        return False

    if inicio >= n:

        return False

    fim = inicio
    i = inicio

    while i < n:
        s = linhas[i].strip()

        if not s or s.startswith("#"):
            j = i + 1
            while j < n and not linhas[j].strip():
                j += 1

            if j < n and linhas[j].strip().startswith(("import ", "from ")):
                i = j
                continue
            else:
                fim = i
                break

        if s.startswith(("import ", "from ")):
            while linhas[i].rstrip().endswith("\\") and i + 1 < n:
                i += 1
            fim = i + 1
            i += 1
            continue

        fim = i
        break

    if fim <= inicio:

        return False

    unidades = _coletar_unidades_import(linhas, inicio, fim)

    if not unidades:

        return False

    unidades.sort(key=lambda u: (_grupo_import(u), _modulo_raiz_import(u), u[0].strip()))

    novo_bloco: list[str] = []
    grupo_atual = -1

    for unidade in unidades:
        g = _grupo_import(unidade)

        if grupo_atual != -1 and g != grupo_atual:
            novo_bloco.append("\n")

        novo_bloco.extend(unidade)
        grupo_atual = g

    bloco_original = linhas[inicio:fim]

    if novo_bloco == bloco_original:

        return False

    linhas[inicio:fim] = novo_bloco
    path.write_text("".join(linhas), encoding="utf-8")

    return True

# ─────────────────────────────────────────────────────
# Relatório TXT
# ─────────────────────────────────────────────────────

def _gerar_txt(
    raiz: Path,
    total_arquivos: int,
    norm: int,
    compactados: int,
    avisos_por_arquivo: dict[str, int],
    repetidas: list[tuple[str, int]],
    imports_removidos: dict[str, int],
    imports_ordenados: list[str],
) -> None:
    sep = "─" * 60
    linhas: list[str] = []

    linhas.append("=" * 60)
    linhas.append("  RELATÓRIO DO PROJETO")
    linhas.append(f"  {raiz}")
    linhas.append("=" * 60)
    linhas.append("")
    linhas.append(f"  Arquivos analisados           : {total_arquivos}")
    linhas.append(f"  Cabeçalhos normalizados       : {norm}")
    linhas.append(f"  Arquivos compactados          : {compactados}")
    linhas.append(f"  Funções com aviso             : {sum(avisos_por_arquivo.values())}")
    linhas.append(f"  Imports removidos             : {sum(imports_removidos.values())} linha(s)")
    linhas.append(f"  Arquivos com imports ordenados: {len(imports_ordenados)}")
    linhas.append("")

    linhas.append(sep)
    linhas.append("  ETAPA 3 — Avisos em funções")
    linhas.append(sep)

    if avisos_por_arquivo:
        for arq, n in sorted(avisos_por_arquivo.items(), key=lambda x: -x[1]):
            linhas.append(f"  ⚠️  {arq}  →  {n} aviso(s)")
    else:
        linhas.append("  ✅  Nenhum problema detectado.")

    linhas.append("")

    linhas.append(sep)
    linhas.append("  ETAPA 4 — Strings repetidas")
    linhas.append(sep)

    if repetidas:
        linhas.append(f"  {'Vezes':>5}  String")
        linhas.append(f"  {'─' * 5}  {'─' * 50}")

        for s, n in repetidas:
            s_limpa = s[:70].replace("\n", "↵")
            linhas.append(f'  {n:>5}x  "{s_limpa}"')
    else:
        linhas.append("  ✅  Nenhuma string repetida.")

    linhas.append("")

    linhas.append(sep)
    linhas.append("  ETAPA 5 — Imports não utilizados removidos")
    linhas.append(sep)

    if imports_removidos:
        for arq, n in imports_removidos.items():
            linhas.append(f"  ✂️   {arq}  →  {n} linha(s) removida(s)")
    else:
        linhas.append("  ✅  Nenhum import não utilizado.")

    linhas.append("")

    linhas.append(sep)
    linhas.append("  ETAPA 6 — Imports ordenados")
    linhas.append(sep)

    if imports_ordenados:
        for arq in imports_ordenados:
            linhas.append(f"  🔀  {arq}")
    else:
        linhas.append("  ✅  Imports já estavam ordenados.")

    linhas.append("")
    linhas.append("=" * 60)
    linhas.append("  Análise concluída!")
    linhas.append("=" * 60)

    saida = raiz / "relatorio_codigo.txt"
    saida.write_text("\n".join(linhas), encoding="utf-8")

# ─────────────────────────────────────────────────────
# Principal — chamado pela IDE via _FormataThread
# ─────────────────────────────────────────────────────

def analisar_projeto(projeto_path: Path) -> None:
    """Ponto de entrada chamado pela IDE.

    Args:
        projeto_path: caminho raiz do projeto do usuário
                      (MainWindow.current_project_path)
    """
    from LOG_.log_print import log_print

    raiz = Path(projeto_path)
    arquivos = _listar_arquivos_python(raiz)

    total = len(arquivos)

    log_print.info(f"📁 {total} arquivo(s) encontrado(s)\n")

    log_print.info("🏷️  Etapa 0: inserindo nome no topo dos arquivos...")
    nomes_inseridos = sum(1 for p in arquivos if _inserir_nome_no_topo(p, raiz))
    log_print.info(f"   → {nomes_inseridos} arquivo(s) atualizado(s)\n")

    log_print.info("🔧 Etapa 1: normalizando cabeçalhos...")
    norm = sum(1 for p in arquivos if _normalizar_cabecalhos_arquivo(p))
    log_print.info(f"   → {norm} arquivo(s) normalizado(s)\n")

    log_print.info("🧹 Etapa 2: compactando layout inteligente...")
    compactados = sum(1 for p in arquivos if _compactar_layout_inteligente(p))
    log_print.info(f"   → {compactados} arquivo(s) compactado(s)\n")

    log_print.info("🔍 Etapa 3: analisando funções...")
    avisos_por_arquivo: dict[str, int] = {}
    for path in arquivos:
        n = _processar_avisos_arquivo(path)
        if n:
            chave = str(path.relative_to(raiz))
            avisos_por_arquivo[chave] = n
            log_print.info(f"   ⚠️ {chave} — {n} função(ões)")
    if not avisos_por_arquivo:
        log_print.info("   ✅ Nenhum problema detectado.")
    log_print.info(f"   → {sum(avisos_por_arquivo.values())} função(ões) com aviso(s)")

    log_print.info("🔁 Etapa 4: detectando strings repetidas...")
    repetidas = _detectar_strings_repetidas(arquivos)
    if repetidas:
        for s, n in repetidas:
            log_print.info(f'   {n:>5}x  "{s[:80]}"')
    else:
        log_print.info("   ✅ Nenhuma string repetida.")

    log_print.info("🗑️  Etapa 5: removendo imports não utilizados...")
    imports_removidos: dict[str, int] = {}
    for path in arquivos:
        n = _remover_imports_nao_usados(path)
        if n:
            chave = str(path.relative_to(raiz))
            imports_removidos[chave] = n
            log_print.info(f"   ✂️  {chave} — {n} linha(s) removida(s)")
    if not imports_removidos:
        log_print.info("   ✅ Nenhum import não utilizado.")

    log_print.info("📦 Etapa 6: ordenando imports...")
    imports_ordenados: list[str] = []
    for path in arquivos:
        if _ordenar_imports_arquivo(path):
            chave = str(path.relative_to(raiz))
            imports_ordenados.append(chave)
            log_print.info(f"   🔀 {chave}")
    if not imports_ordenados:
        log_print.info("   ✅ Imports já estavam ordenados.")

    _gerar_txt(raiz, total, norm, compactados, avisos_por_arquivo, repetidas, imports_removidos, imports_ordenados)
    log_print.ok("🎉 Análise concluída!")
