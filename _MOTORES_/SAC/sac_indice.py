
# _MOTORES_/SAC/sac_indice.py

import ast
import os
from pathlib import Path
from PySide6.QtCore import QObject, QThread, QTimer, Signal
from LOG_.log import log
_ARQ = "sac_indice.py"

PASTAS_EXCLUIDAS = {
    "_GERENTE_PROJETO_", ".venv", ".idea", ".git", "__pycache__",
    "venv", "env", ".env", ".nox", ".tox", ".hen", ".hen",
    "NUCLEO", "_NUCLEO_", "SAC", "_SAC_", "X_CONTEXTOS",
    ".zed", ".RESUMO",
}


def _preferencias_ignorar() -> tuple[set[str], set[str]]:
    try:
        from .configuracao import sac_config_global

        cfg = sac_config_global()
        pastas = set(cfg.obter("indice", "pastas_ignorar", []))
        arquivos = set(cfg.obter("formatar", "arquivos_ignorar", []))
        return pastas, arquivos
    except Exception:
        return set(), set()


# Fallback para extensões de texto — lido do config em runtime
_EXT_TEXTO_PADRAO: frozenset = frozenset({
    ".py", ".html", ".htm", ".css", ".scss", ".less",
    ".js", ".ts", ".jsx", ".tsx", ".vue", ".svelte",
    ".json", ".yaml", ".yml", ".toml", ".cfg", ".ini",
    ".txt", ".md", ".rst", ".xml", ".svg",
    ".sh", ".bat", ".ps1", ".env",
})
# Nomes especiais sem extensão — sempre contados como texto (fundamental, não vai pro config)
_NOMES_TEXTO: frozenset = frozenset({
    ".gitignore", ".gitattributes", ".editorconfig",
    "Makefile", "Procfile", "Dockerfile",
})

# ⚠️  função grande (67 linhas)
def _varrer_arquivo(path: Path) -> dict:
    try:
        codigo = path.read_text(encoding="utf-8")
        tree   = ast.parse(codigo)
    except Exception as e:

        return {

            "erro": str(e),
            "funcoes": [], "classes": [], "imports": [], "chamadas": [], "linhas": 0,
        }

    funcoes: list  = []
    classes: list  = []
    imports: set   = set()
    chamadas: set  = set()
    linhas: int    = len(codigo.splitlines())

    # ── Funções e classes (top-level + métodos de classe) ────────────────────
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            desc = ast.get_docstring(node) or "Sem descrição"
            funcoes.append({
                "nome":     node.name,
                "descricao": desc.strip().split("\n")[0],
                "linhas":   node.end_lineno - node.lineno + 1,
            })
        elif isinstance(node, ast.ClassDef):
            desc_cls = ast.get_docstring(node) or "Sem descrição"
            classes.append({
                "nome":     node.name,
                "descricao": desc_cls.strip().split("\n")[0],
            })
            # Métodos da classe — corrige o bug "Funções: 0"
            for membro in node.body:
                if isinstance(membro, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    desc_m = ast.get_docstring(membro) or "Sem descrição"
                    funcoes.append({
                        "nome":     f"{node.name}.{membro.name}",
                        "descricao": desc_m.strip().split("\n")[0],
                        "linhas":   membro.end_lineno - membro.lineno + 1,
                    })

    # ── Imports e chamadas (walk completo) ───────────────────────────────────
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            # Captura TODAS as partes do caminho, não só a primeira.
            # Importações do próprio pacote são indexadas como módulos locais.
            for parte in node.module.split("."):
                if parte:
                    imports.add(parte)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                for parte in alias.name.split("."):
                    if parte:
                        imports.add(parte)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            chamadas.add(node.func.id)

    return {

        "funcoes":  funcoes,
        "classes":  classes,
        "imports":  sorted(imports),
        "chamadas": sorted(chamadas),
        "linhas":   linhas,
    }

class _TrabalhoIndice(QObject):
    concluido = Signal(dict, dict, dict)

    def __init__(self, projeto_path: Path, fila: list, indice_atual: dict):
        super().__init__()
        self._projeto = projeto_path
        self._fila    = fila
        self._indice  = indice_atual.copy()


    def _contar_linhas_projeto(self) -> int:
        """Conta linhas de TODOS os arquivos de texto do projeto, não só .py.
        Usado para mostrar o total real em projetos web/mistos."""
        try:
            from .configuracao import sac_config_global
            _cfg      = sac_config_global()
            _ext_raw  = _cfg.obter("indice", "extensoes_texto", [])
            _extra    = _cfg.obter("indice", "pastas_ignorar", [])
            arquivos_ignorados = set(
                _cfg.obter("formatar", "arquivos_ignorar", [])
            )
            ext_texto = frozenset(_ext_raw) if _ext_raw else _EXT_TEXTO_PADRAO
            ignorar   = PASTAS_EXCLUIDAS | set(_extra)
        except Exception:
            ext_texto = _EXT_TEXTO_PADRAO
            ignorar   = PASTAS_EXCLUIDAS
            arquivos_ignorados = set()

        total     = 0
        pendentes = [self._projeto]
        while pendentes:
            pasta = pendentes.pop()
            try:
                entradas = list(os.scandir(pasta))
            except PermissionError:
                continue
            for entry in entradas:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in ignorar:
                        pendentes.append(Path(entry.path))
                else:
                    p = Path(entry.path)
                    if (
                        p.name not in arquivos_ignorados
                        and (
                            p.suffix.lower() in ext_texto
                            or p.name in _NOMES_TEXTO
                        )
                    ):
                        try:
                            total += p.read_text(encoding="utf-8", errors="ignore").count("\n") + 1
                        except Exception:
                            pass
        return total

    def executar(self):
        log.info(_ARQ, "executar", f"processando {len(self._fila)} arquivo(s)")

        for arquivo in self._fila:
            if not arquivo.exists() or arquivo.suffix != ".py":
                chave = str(arquivo.relative_to(self._projeto))
                self._indice.pop(chave, None)
                continue
            try:
                chave = str(arquivo.relative_to(self._projeto))
                self._indice[chave] = _varrer_arquivo(arquivo)
            except Exception as e:
                log.erro(_ARQ, "executar", f"erro em {arquivo.name}: {e}")

        grafo   = self._construir_grafo()
        modulos = self._construir_modulos()
        # Conta linhas de TODOS os arquivos de texto (HTML, CSS, JS, etc.)
        modulos["__total_linhas__"] = self._contar_linhas_projeto()
        log.ok(_ARQ, "executar", f"índice pronto — {len(self._indice)} arquivos")
        self.concluido.emit(self._indice, grafo, modulos)

    def _construir_grafo(self) -> dict:
        nos: list    = []
        arestas: list = []
        # mapa: stem do arquivo → chave completa
        mapa: dict[str, str] = {}

        for chave, info in self._indice.items():
            path = Path(chave)
            nos.append({
                "id":     chave,
                "label":  path.name,
                "pasta":  str(path.parent),
                "linhas": info.get("linhas", 0),
                "funcoes": len(info.get("funcoes", [])),
            })
            # stem do arquivo (sem extensão) → chave
            mapa[path.stem] = chave
            # NÃO mapeia path.parent.name → chave (causava falsos positivos e
            # sobrescrevia entradas a cada arquivo da mesma pasta)

        for chave, info in self._indice.items():
            for imp in info.get("imports", []):
                destino = mapa.get(imp)
                if destino and destino != chave:
                    arestas.append({"origem": chave, "destino": destino})

        log.info(
            _ARQ, "_construir_grafo",
            f"{len(nos)} nós · {len(arestas)} arestas"
        )

        return {"nos": nos, "arestas": arestas}

    def _construir_modulos(self) -> dict:
        pastas: dict = {}
        for chave, info in self._indice.items():
            pasta = str(Path(chave).parent)
            if pasta not in pastas:
                pastas[pasta] = {"arquivos": 0, "funcoes": 0, "classes": 0, "linhas": 0}
            pastas[pasta]["arquivos"] += 1
            pastas[pasta]["funcoes"]  += len(info.get("funcoes", []))
            pastas[pasta]["classes"]  += len(info.get("classes", []))
            pastas[pasta]["linhas"]   += info.get("linhas", 0)

        return pastas

class GerenciadorIndice(QObject):
    indice_atualizado = Signal(dict, dict, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._projeto_path: Path | None = None
        self._indice: dict = {}
        self._fila:   list = []

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self._processar_fila)

        self._thread: QThread | None = None
        self._worker = None

    def definir_projeto(self, projeto_path: Path | None):
        # Para a thread anterior antes de redefinir o projeto.
        # Sem isso, ao trocar de projeto rapidamente dois os.scandir
        # rodam em paralelo saturando o disco.
        self._cancelar_thread_atual()
        self._timer.stop()
        self._projeto_path = Path(projeto_path) if projeto_path else None
        self._indice = {}
        self._fila   = []
        if self._projeto_path:
            log.info(
                _ARQ, "definir_projeto",
                f"projeto definido (sem varredura): {self._projeto_path.name}",
            )
        # Varredura removida: nao roda os.scandir ao abrir o projeto.
        # Indexação completa só dispara ao clicar em Analisar na aba SAC.

    def ao_arquivo_salvo(self, caminho):
        if not self._projeto_path:

            return

        path = Path(caminho)
        if path.suffix != ".py":

            return

        pastas_ignoradas, arquivos_ignorados = _preferencias_ignorar()
        if path.name in arquivos_ignorados or any(
            parte in PASTAS_EXCLUIDAS | pastas_ignoradas
            for parte in path.parts
        ):

            return

        if path not in self._fila:
            self._fila.append(path)
        log.info(_ARQ, "ao_arquivo_salvo", f"{path.name} — debounce 5s")
        self._timer.start()

    def _indexar_projeto_completo(self):
        if not self._projeto_path:

            return

        # os.scandir e mais rapido que os.walk: reaproveita descritores
        # de diretorio abertos pelo SO, reduz syscalls em projetos grandes.
        pastas_ignoradas, arquivos_ignorados = _preferencias_ignorar()
        pendentes = [self._projeto_path]
        while pendentes:
            pasta = pendentes.pop()
            try:
                entradas = list(os.scandir(pasta))
            except PermissionError:
                continue
            for entry in entradas:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in PASTAS_EXCLUIDAS | pastas_ignoradas:
                        pendentes.append(Path(entry.path))
                elif (
                    entry.name.endswith(".py")
                    and entry.name not in arquivos_ignorados
                ):
                    p = Path(entry.path)
                    if p not in self._fila:
                        self._fila.append(p)

        log.info(_ARQ, "_indexar_projeto_completo", f"{len(self._fila)} arquivos na fila")
        self._timer.start(500)

    def _processar_fila(self):
        if not self._fila or not self._projeto_path:
            log.aviso(_ARQ, "_processar_fila", "fila vazia — nada a processar")

            return

        fila = self._fila.copy()
        self._fila.clear()

        log.info(_ARQ, "_processar_fila", f"iniciando QThread com {len(fila)} arquivo(s)")

        self._cancelar_thread_atual()
        self._thread = QThread()
        self._worker = _TrabalhoIndice(self._projeto_path, fila, self._indice)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.executar)
        self._worker.concluido.connect(self._ao_concluir)
        self._worker.concluido.connect(self._thread.quit)
        self._thread.start()

    def _cancelar_thread_atual(self):
        """Para a thread de indexacao em andamento sem bloquear a UI.

        Usa quit() + wait(500ms) para dar chance de terminar limpo.
        Se nao terminar em 500ms, forca terminate(). O worker nao tem
        ponto de cancelamento proprio -- o terminate() e aceitavel aqui
        pois o worker so le arquivos (nao escreve estado compartilhado).
        """
        if self._thread is not None and self._thread.isRunning():
            try:
                if self._worker is not None:
                    self._worker.concluido.disconnect()
            except RuntimeError:
                pass
            self._thread.quit()
            if not self._thread.wait(500):
                self._thread.terminate()
                self._thread.wait(200)
            log.info(_ARQ, "_cancelar_thread_atual", "thread de indexacao anterior encerrada")
        self._thread  = None
        self._worker  = None

    def encerrar(self):
        """Para o debounce e finaliza qualquer worker ativo."""
        self._timer.stop()
        self._fila.clear()
        self._cancelar_thread_atual()

    def _ao_concluir(self, indice: dict, grafo: dict, modulos: dict):
        self._indice = indice
        log.ok(_ARQ, "_ao_concluir", f"índice atualizado — {len(indice)} arquivos")
        self.indice_atualizado.emit(indice, grafo, modulos)

    @property
    def indice(self) -> dict:

        return self._indice
