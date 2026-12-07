# 📁 _PAINEL_DIREITO_/Ias/ias_ast_scanner.py
"""
Scanner AST real do projeto — base de tudo no hen_ia.

Usa o módulo `ast` nativo do Python (sem dependências externas).
Para JS/TS usa regex leve (ast só funciona em Python).

Extrai por arquivo:
  - classes (com métodos, herança, decorators, docstring)
  - funções top-level (com parâmetros, async, docstring)
  - imports (locais e externos)
  - variáveis de módulo

Gera também:
  - grafo de dependências internas
  - detecção de erros de sintaxe
  - índice compacto para o system prompt
"""

import ast
import re
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional
# ─────────────────────────────────────────────────────────────────────────────
# Estruturas de dados
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class FuncaoInfo:
    nome:       str
    params:     list[str]
    is_async:   bool = False
    decorators: list[str] = field(default_factory=list)
    docstring:  Optional[str] = None
    linha:      int = 0

    def assinatura(self) -> str:
        prefix = "async " if self.is_async else ""
        params = ", ".join(self.params[:6])
        if len(self.params) > 6:
            params += ", ..."
        decs = "".join(f"@{d} " for d in self.decorators)

        return f"{decs}{prefix}def {self.nome}({params})"

@dataclass
class AtributoInfo:
    nome:  str
    tipo:  Optional[str] = None   # tipo detectado por AST (ex: "QTableWidget")
    linha: int = 0


@dataclass
class ClasseInfo:
    nome:      str
    bases:     list[str]
    metodos:   list[FuncaoInfo]   = field(default_factory=list)
    atributos: list[AtributoInfo] = field(default_factory=list)  # self.xxx = ...
    docstring: Optional[str] = None
    linha:     int = 0

    def assinatura(self) -> str:
        bases = f"({', '.join(self.bases)})" if self.bases else ""

        return f"class {self.nome}{bases}"

@dataclass
class ArquivoInfo:
    caminho:      str
    linguagem:    str
    linhas:       int
    classes:      list[ClasseInfo]  = field(default_factory=list)
    funcoes:      list[FuncaoInfo]  = field(default_factory=list)
    imports:      list[str]         = field(default_factory=list)   # todos
    imports_locais: list[str]       = field(default_factory=list)   # só do projeto
    variaveis:    list[str]         = field(default_factory=list)
    erro_sintaxe: Optional[str]     = None

    @property
    def nome(self) -> str:
        return Path(self.caminho).name

    @property
    def stem(self) -> str:
        return Path(self.caminho).stem

    def tem_conteudo(self) -> bool:
        return bool(self.classes or self.funcoes)

@dataclass
class ProjetoAST:
    raiz:     str
    arquivos: dict[str, ArquivoInfo] = field(default_factory=dict)

    # ── Análise ──────────────────────────────────────────────────────────────

    def stems(self) -> set[str]:
        return {Path(c).stem for c in self.arquivos}

    def resolver_locais(self):
        """Preenche imports_locais em cada arquivo baseado nos stems do projeto."""
        projeto_stems = self.stems()
        for info in self.arquivos.values():
            info.imports_locais = [i for i in info.imports if i in projeto_stems]

    def grafo_deps(self) -> dict[str, list[str]]:
        """Retorna {nome_arquivo: [dependencias_locais]}."""

        return {

            Path(c).name: info.imports_locais
            for c, info in self.arquivos.items()
        }

    def n_funcoes(self) -> int:
        return sum(len(a.funcoes) for a in self.arquivos.values())

    def n_classes(self) -> int:
        return sum(len(a.classes) for a in self.arquivos.values())

    def n_linhas(self) -> int:
        return sum(a.linhas for a in self.arquivos.values())

    def arquivos_com_erro(self) -> list[ArquivoInfo]:
        return [a for a in self.arquivos.values() if a.erro_sintaxe]

    def para_dict(self) -> dict:
        """Serializa para JSON (salvo em .hen/dependencias.json)."""
        resultado = {}
        for caminho, info in self.arquivos.items():
            try:
                rel = str(Path(caminho).relative_to(self.raiz))
            except ValueError:
                rel = info.nome

            resultado[rel] = {
                "linguagem": info.linguagem,
                "linhas": info.linhas,
                "classes": [
                    {
                        "nome": c.nome,
                        "bases": c.bases,
                        "metodos": [m.nome for m in c.metodos],
                        "atributos": [
                            {"nome": a.nome, "tipo": a.tipo}
                            for a in c.atributos
                        ],
                        "docstring": c.docstring,
                    }
                    for c in info.classes
                ],
                "funcoes": [
                    {
                        "nome": f.nome,
                        "params": f.params,
                        "async": f.is_async,
                        "docstring": f.docstring,
                    }
                    for f in info.funcoes
                ],
                "imports_locais": info.imports_locais,
                "imports_externos": [i for i in info.imports if i not in (info.imports_locais or [])],
                "erro_sintaxe": info.erro_sintaxe,
            }

        return resultado

# ─────────────────────────────────────────────────────────────────────────────
# Scanner principal
# ─────────────────────────────────────────────────────────────────────────────

def escanear_projeto(raiz: Path, arquivos: dict[str, str]) -> ProjetoAST:
    """
    Escaneia todos os arquivos e retorna um ProjetoAST completo.
    arquivos: {caminho_absoluto: conteudo}
    """
    projeto = ProjetoAST(raiz=str(raiz))

    for caminho, conteudo in arquivos.items():
        ext = Path(caminho).suffix.lower()
        if ext == ".py":
            info = _escanear_python(caminho, conteudo)
        elif ext in (".js", ".ts", ".jsx", ".tsx"):
            info = _escanear_js(caminho, conteudo)
        else:
            info = ArquivoInfo(
                caminho=caminho,
                linguagem=ext.lstrip(".") or "txt",
                linhas=len(conteudo.splitlines()),
            )
        projeto.arquivos[caminho] = info

    projeto.resolver_locais()

    return projeto

# ─────────────────────────────────────────────────────────────────────────────
# Scanner Python — AST real
# ─────────────────────────────────────────────────────────────────────────────

# ⚠️  função grande (51 linhas)
def _escanear_python(caminho: str, conteudo: str) -> ArquivoInfo:
    linhas = len(conteudo.splitlines())
    info = ArquivoInfo(caminho=caminho, linguagem="python", linhas=linhas)

    try:
        tree = ast.parse(conteudo, filename=caminho)
    except SyntaxError as e:
        info.erro_sintaxe = f"SyntaxError L{e.lineno}: {e.msg}"

        return info

    # ── Imports ──────────────────────────────────────────────────────────────
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                info.imports.append(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                info.imports.append(node.module.split(".")[0])

    # ── Variáveis de módulo (nível raiz) ─────────────────────────────────────
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    info.variaveis.append(target.id)

    # ── Classes ──────────────────────────────────────────────────────────────
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [_nome_node(b) for b in node.bases]
            doc = ast.get_docstring(node)
            cls = ClasseInfo(
                nome=node.name,
                bases=bases,
                docstring=doc[:120] if doc else None,
                linha=node.lineno,
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    cls.metodos.append(_func_info(item))
            cls.atributos = _extrair_atributos(node)   # Item B: self.xxx
            info.classes.append(cls)

    # ── Funções top-level ────────────────────────────────────────────────────
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info.funcoes.append(_func_info(node))

    info.imports = list(dict.fromkeys(info.imports))

    return info

def _func_info(node) -> FuncaoInfo:
    params = []
    for arg in node.args.args:
        params.append(arg.arg)
    for arg in node.args.kwonlyargs:
        params.append(arg.arg)
    if node.args.vararg:
        params.append(f"*{node.args.vararg.arg}")
    if node.args.kwarg:
        params.append(f"**{node.args.kwarg.arg}")

    decs = []
    for d in node.decorator_list:
        if isinstance(d, ast.Name):
            decs.append(d.id)
        elif isinstance(d, ast.Attribute):
            decs.append(_nome_node(d))

    doc = ast.get_docstring(node)

    return FuncaoInfo(

        nome=node.name,
        params=params,
        is_async=isinstance(node, ast.AsyncFunctionDef),
        decorators=decs,
        docstring=doc[:80] if doc else None,
        linha=node.lineno,
    )

_CONSTRUTORES = {"__init__", "_build", "_setup", "_criar", "_init_ui",
                  "_create", "_build_ui", "_setup_ui", "_init", "_construir"}


def _extrair_atributos(cls_node: ast.ClassDef) -> list:
    """
    Extrai atributos de instância (self.xxx = ...) de __init__ e métodos
    construtores. Detecta o tipo quando possível via AST.
    """
    atributos: list = []
    vistos:    set  = set()

    for metodo in cls_node.body:
        if not isinstance(metodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if metodo.name not in _CONSTRUTORES:
            continue

        for stmt in ast.walk(metodo):
            # self.xxx = Algo(...)
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if (isinstance(target, ast.Attribute)
                            and isinstance(target.value, ast.Name)
                            and target.value.id == "self"
                            and target.attr not in vistos):
                        tipo = _tipo_da_expr(stmt.value)
                        atributos.append(AtributoInfo(
                            nome=target.attr,
                            tipo=tipo,
                            linha=stmt.lineno,
                        ))
                        vistos.add(target.attr)

            # self.xxx: Tipo = Algo(...)
            elif isinstance(stmt, ast.AnnAssign):
                if (isinstance(stmt.target, ast.Attribute)
                        and isinstance(stmt.target.value, ast.Name)
                        and stmt.target.value.id == "self"
                        and stmt.target.attr not in vistos):
                    tipo = _nome_node(stmt.annotation)
                    atributos.append(AtributoInfo(
                        nome=stmt.target.attr,
                        tipo=tipo,
                        linha=stmt.lineno,
                    ))
                    vistos.add(stmt.target.attr)

    return atributos


def _tipo_da_expr(node) -> Optional[str]:
    """Tenta extrair o tipo de uma expressão (chamada de construtor)."""
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            return node.func.id
        if isinstance(node.func, ast.Attribute):
            return node.func.attr
    return None


def _nome_node(node) -> str:
    if isinstance(node, ast.Name):

        return node.id

    if isinstance(node, ast.Attribute):

        return f"{_nome_node(node.value)}.{node.attr}"

    return "?"

# ─────────────────────────────────────────────────────────────────────────────
# Scanner JS/TS — regex leve
# ─────────────────────────────────────────────────────────────────────────────

_RE_JS_CLASS  = re.compile(r"(?:export\s+)?class\s+(\w+)(?:\s+extends\s+(\w+))?")
_RE_JS_FUNC   = re.compile(r"(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\(([^)]*)\)")
_RE_JS_ARROW  = re.compile(r"(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*=>")
_RE_JS_IMPORT = re.compile(r"""(?:import|require)\s*(?:\{[^}]*\}|[\w*]+)\s*(?:from\s*)?['"]([^'"]+)['"]""")

def _escanear_js(caminho: str, conteudo: str) -> ArquivoInfo:
    ext = Path(caminho).suffix.lower().lstrip(".")
    linhas = len(conteudo.splitlines())
    info = ArquivoInfo(caminho=caminho, linguagem=ext, linhas=linhas)

    for m in _RE_JS_CLASS.finditer(conteudo):
        bases = [m.group(2)] if m.group(2) else []
        info.classes.append(ClasseInfo(nome=m.group(1), bases=bases))

    for m in _RE_JS_FUNC.finditer(conteudo):
        params = [p.strip() for p in m.group(2).split(",") if p.strip()]
        info.funcoes.append(FuncaoInfo(nome=m.group(1), params=params))

    for m in _RE_JS_ARROW.finditer(conteudo):
        params = [p.strip() for p in m.group(2).split(",") if p.strip()]
        info.funcoes.append(FuncaoInfo(nome=m.group(1), params=params))

    for m in _RE_JS_IMPORT.finditer(conteudo):
        modulo = m.group(1)
        if not modulo.startswith("."):
            info.imports.append(modulo.split("/")[0])
        else:
            info.imports.append(Path(modulo).stem)

    info.imports = list(dict.fromkeys(info.imports))

    return info

# ─────────────────────────────────────────────────────────────────────────────
# Geração do índice para o system prompt
# ─────────────────────────────────────────────────────────────────────────────

# ⚠️  função grande (76 linhas)
def indice_para_ia(projeto: ProjetoAST, raiz: Path) -> str:
    """
    Gera o índice compacto que vai no system prompt.
    Hierárquico, legível, sem desperdício de tokens.
    """
    linhas = [
        f"# Projeto: {raiz.name}",
        f"# {len(projeto.arquivos)} arquivos · "
        f"{projeto.n_linhas()} linhas · "
        f"{projeto.n_classes()} classes · "
        f"{projeto.n_funcoes()} funções",
        "",
    ]

    # Erros de sintaxe primeiro
    erros = projeto.arquivos_com_erro()
    if erros:
        linhas.append("## ⚠ Erros de sintaxe")
        for a in erros:
            linhas.append(f"  {a.nome}: {a.erro_sintaxe}")
        linhas.append("")

    # Grafo de dependências (só os que têm)
    grafo = {k: v for k, v in projeto.grafo_deps().items() if v}
    if grafo:
        linhas.append("## Dependências internas")
        for arq, deps in grafo.items():
            linhas.append(f"  {arq} → {', '.join(deps)}")
        linhas.append("")

    # Índice por arquivo
    linhas.append("## Índice")
    for caminho, info in sorted(projeto.arquivos.items()):
        try:
            rel = str(Path(caminho).relative_to(raiz))
        except ValueError:
            rel = info.nome

        partes = [f"### {rel}  ({info.linhas}L)"]

        if info.erro_sintaxe:
            partes.append(f"  ⚠ {info.erro_sintaxe}")
            linhas.extend(partes)
            linhas.append("")
            continue

        for cls in info.classes:
            doc = f"  # {cls.docstring}" if cls.docstring else ""
            partes.append(f"  {cls.assinatura()}{doc}")
            for m in cls.metodos:
                # Mostra só métodos públicos + __init__
                if m.nome.startswith("__") and m.nome not in ("__init__", "__str__", "__repr__", "__call__"):
                    continue
                partes.append(f"    {m.assinatura()}")
            # Atributos de instância com tipo (widgets Qt, QThread, etc.)
            for atr in cls.atributos:
                if atr.tipo:
                    partes.append(f"    .{atr.nome}: {atr.tipo}")

        for fn in info.funcoes:
            doc = f"  # {fn.docstring}" if fn.docstring else ""
            partes.append(f"  {fn.assinatura()}{doc}")

        externos = [i for i in info.imports if i not in info.imports_locais]
        if externos:
            partes.append(f"  imports: {', '.join(externos[:8])}")

        # Sempre inclui o arquivo no índice (mesmo sem classes/funções)
        # para que a IA saiba que ele existe e possa pedir com [VER:]
        if len(partes) == 1:
            partes.append("  (sem classes/funções)")
        linhas.extend(partes)
        linhas.append("")

    linhas += [
        "---",
        "Para ver um arquivo completo use: [VER: caminho/arquivo.py]",
    ]

    return "\n".join(linhas)
