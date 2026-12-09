"""Gera um .spec portátil e version resource opcional para o build local."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from PySide6.QtCore import Signal
from _MOTORES_.EXECUTAVEL.gitignore import (
    GitIgnore,
    expandir_arquivos_dados,
)
from _MOTORES_.EXECUTAVEL.build_safety import (
    eh_gerador_chaves,
    filtrar_imports_administrativos,
)
from _MOTORES_.EXECUTAVEL.requirements import nomes_distribuicao_requisitos
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from LOG_.log import log

_ARQ = "executavel.gerador_spec"

def _relativo_seguro(valor: str, raiz: Path, campo: str) -> str:
    texto = str(valor or "").strip()
    if not texto:
        return ""
    caminho = Path(texto)
    if caminho.is_absolute():
        raise ValueError(f"{campo} deve ser relativo à pasta do projeto.")
    resolvido = (raiz / caminho).resolve()
    try:
        rel = resolvido.relative_to(raiz.resolve())
    except ValueError as exc:
        raise ValueError(f"{campo} não pode sair da pasta do projeto.") from exc
    if not resolvido.exists():
        raise FileNotFoundError(f"{campo} não existe: {texto}")
    return rel.as_posix()


def _destino_seguro(valor: str, campo: str) -> str:
    destino = str(valor or ".").replace("\\", "/").strip()
    partes = Path(destino).parts
    if Path(destino).is_absolute() or re.match(r"^[A-Za-z]:", destino) or ".." in partes:
        raise ValueError(f"{campo} não pode sair da pasta do executável.")
    return destino or "."


def gerar_spec(python_pyinstaller: str, caminho_projeto: str, config: dict,
               hidden_imports=None, analysis_paths=None, progresso=None) -> str:
    def informar(mensagem: str) -> None:
        if callable(progresso):
            progresso(mensagem)

    raiz = Path(caminho_projeto).resolve()
    gitignore = GitIgnore.from_project(raiz)
    caminhos_analise = [
        str(Path(caminho).resolve())
        for caminho in (analysis_paths or [])
        if str(caminho).strip()
    ]
    nome = str(config.get("nome") or "").strip()
    if not nome or not re.fullmatch(r"[A-Za-z0-9_. -]+", nome) or nome in {".", ".."}:
        raise ValueError("O nome do executável contém caracteres inválidos.")
    entrada = _relativo_seguro(config.get("ponto_entrada", "main.py"), raiz, "Ponto de entrada")
    if not entrada.lower().endswith(".py"):
        raise ValueError("O ponto de entrada deve ser um arquivo Python (.py).")
    if eh_gerador_chaves(entrada):
        raise ValueError("gerador_chaves.py é administrativo e não pode ser o ponto de entrada.")

    pasta_build = raiz / ".hen" / "executavel" / "build"
    pasta_build.mkdir(parents=True, exist_ok=True)
    spec_path = pasta_build / f"{nome}.spec"

    dados = []
    for itens, rotulo, permite_ignorados in (
        (config.get("add_data", []) or [], "Arquivo de dados", False),
        (config.get("arquivos_extra", []) or [], "Arquivo extra", True),
    ):
        for item in itens:
            if not isinstance(item, dict):
                continue
            origem = _relativo_seguro(item.get("origem", ""), raiz, rotulo)
            destino = _destino_seguro(
                item.get("destino", "."), "Destino dos dados"
            )
            if origem:
                incluir_ignorados = (
                    permite_ignorados
                    and bool(item.get("incluir_ignorados", False))
                )
                informar(f"Preparando dados do executável: {origem}")
                expandidos = expandir_arquivos_dados(
                    raiz,
                    origem,
                    destino,
                    gitignore,
                    incluir_ignorados=incluir_ignorados,
                    progresso=lambda texto, origem=origem: informar(
                        f"Preparando {origem}: {texto}"
                    ),
                )
                dados.extend(
                    (arquivo, destino_item)
                    for arquivo, destino_item in expandidos
                    if not eh_gerador_chaves(arquivo)
                )

    arquivo_requisitos = raiz / ".hen" / "executavel" / "requirements.txt"
    if arquivo_requisitos.is_file():
        linhas_requisitos = arquivo_requisitos.read_text(
            encoding="utf-8",
            errors="replace",
        ).splitlines()
    else:
        linhas_requisitos = config.get("dependencias", []) or []
    metadados = nomes_distribuicao_requisitos(linhas_requisitos)

    icone = _relativo_seguro(config.get("icone", ""), raiz, "Ícone") if config.get("icone") else ""
    hidden = filtrar_imports_administrativos(
        list(hidden_imports or []) + list(config.get("hidden_imports", []) or [])
    )
    coletar_sub = sorted({
        modulo for valor in (config.get("collect_submodules", []) or [])
        if (modulo := str(valor).strip())
        and modulo.rsplit(".", 1)[-1].casefold() != "gerador_chaves"
    })
    coletar_tudo = sorted({
        modulo for valor in (config.get("collect_all", []) or [])
        if (modulo := str(valor).strip())
        and modulo.rsplit(".", 1)[-1].casefold() != "gerador_chaves"
    })
    linhas = [
        "from pathlib import Path",
        "import importlib.metadata",
        "import importlib.util",
        "import sys",
        f"_analysis_paths = {caminhos_analise!r}",
        "for _path in reversed(_analysis_paths):",
        "    if _path not in sys.path:",
        "        sys.path.insert(0, _path)",
        "from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata",
        "ROOT = Path(SPECPATH).resolve().parents[2]",
        f"_data_cfg = {dados!r}",
        "_data_cfg = [item for item in _data_cfg if Path(item[0]).name.casefold() != 'gerador_chaves.py']",
        "datas = [(str(ROOT / src), dst) for src, dst in _data_cfg]",
        "if (ROOT / 'VERSION').is_file():",
        "    datas.append((str(ROOT / 'VERSION'), '.'))",
        f"_metadata_packages = {metadados!r}",
        "for _package in _metadata_packages:",
        "    datas += copy_metadata(_package)",
        "binaries = []",
        f"hiddenimports = {hidden!r}",
        f"for _pkg in {coletar_sub!r}:",
        "    hiddenimports += collect_submodules(_pkg)",
        f"for _pkg in {coletar_tudo!r}:",
        "    _d, _b, _h = collect_all(_pkg)",
        "    datas += _d",
        "    binaries += _b",
        "    hiddenimports += _h",
        "_winpty_spec = importlib.util.find_spec('winpty')",
        "_winpty_instalado = _winpty_spec is not None",
        "if not _winpty_instalado:",
        "    for _dist_name in ('winpty', 'pywinpty'):",
        "        try:",
        "            importlib.metadata.distribution(_dist_name)",
        "        except importlib.metadata.PackageNotFoundError:",
        "            continue",
        "        _winpty_instalado = True",
        "        break",
        "if _winpty_instalado:",
        "    _winpty_datas, _winpty_binaries, _winpty_hiddenimports = collect_all('winpty')",
        "    datas += _winpty_datas",
        "    binaries += _winpty_binaries",
        "    hiddenimports += _winpty_hiddenimports",
        "    _winpty_roots = list(_winpty_spec.submodule_search_locations or []) if _winpty_spec else []",
        "    if not _winpty_roots:",
        "        for _dist_name in ('pywinpty', 'winpty'):",
        "            try:",
        "                _winpty_package = importlib.metadata.distribution(_dist_name).locate_file('winpty')",
        "            except importlib.metadata.PackageNotFoundError:",
        "                continue",
        "            if _winpty_package.is_dir():",
        "                _winpty_roots.append(str(_winpty_package))",
        "                break",
        "    for _winpty_root in _winpty_roots:",
        "        for _native_name in ('winpty-agent.exe', 'winpty.dll', 'conpty.dll'):",
        "            for _native_path in Path(_winpty_root).rglob(_native_name):",
        "                binaries.append((str(_native_path), 'winpty'))",
        "                binaries.append((str(_native_path), '.'))",
        "binaries = list(dict.fromkeys((str(src), dst) for src, dst in binaries))",
        "datas = [item for item in datas if Path(item[0]).name.casefold() != 'gerador_chaves.py']",
        "hiddenimports = [item for item in hiddenimports if item.rsplit('.', 1)[-1].casefold() != 'gerador_chaves']",
        f"_icon_cfg = {icone!r}",
        "_icon_path = str(ROOT / _icon_cfg) if _icon_cfg else None",
        "_version_path = str(Path(SPECPATH) / 'versionfile.txt')",
        "_version_path = _version_path if Path(_version_path).is_file() else None",
        "a = Analysis(",
        f"    [str(ROOT / {entrada!r})],",
        f"    pathex=[str(ROOT)] + {caminhos_analise!r},",
        "    binaries=binaries,",
        "    datas=datas,",
        "    hiddenimports=hiddenimports,",
        "    hookspath=[],",
        "    hooksconfig={},",
        "    runtime_hooks=[],",
        "    excludes=['gerador_chaves'],",
        "    noarchive=False,",
        "    optimize=0,",
        ")",
        "pyz = PYZ(a.pure)",
        f"_name = {nome!r}",
        f"_console = {bool(config.get('console', False))!r}",
        f"_onefile = {bool(config.get('onefile', False))!r}",
        "if _onefile:",
        "    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name=_name,",
        "              console=_console, icon=_icon_path, version=_version_path)",
        "else:",
        "    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=_name,",
        "              console=_console, icon=_icon_path, version=_version_path)",
        "    coll = COLLECT(exe, a.binaries, a.datas, name=_name)",
    ]
    spec_path.write_text("\n".join(linhas) + "\n", encoding="utf-8")

    version = str(config.get("versao") or "0.1.0").strip().lstrip("vV")
    partes = version.replace("-", ".").split(".")
    partes = (partes + ["0", "0", "0"])[:4]
    partes = [parte if parte.isdigit() else "0" for parte in partes]
    metadata = pasta_build / "versioninfo.yml"
    metadata.write_text(
        "Version: " + ".".join(partes) + "\n"
        + f"FileDescription: {json.dumps(nome, ensure_ascii=False)}\n"
        + f"InternalName: {json.dumps(nome, ensure_ascii=False)}\n"
        + f"OriginalFilename: {json.dumps(nome + '.exe', ensure_ascii=False)}\n"
        + f"ProductName: {json.dumps(nome, ensure_ascii=False)}\n"
        + "Translation: 1033, 1200\n",
        encoding="utf-8",
    )
    version_file = pasta_build / "versionfile.txt"
    try:
        version_file.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        informar("Gerando metadados de versão…")
        subprocess.run(
            [python_pyinstaller, "-m", "pyinstaller_versionfile",
             "--metadata-file", str(metadata), "--outfile", str(version_file)],
            cwd=str(raiz), capture_output=True, text=True, timeout=60,
            **opcoes_processo_sem_console(capturar_saida=True),
        )
    except Exception as exc:
        log.aviso(_ARQ, "gerar_spec", f"Version resource opcional não gerado: {exc}")
    informar(f".spec pronto: {spec_path.name}")
    return str(spec_path)


class GerarSpecThread(_ThreadSegura):
    concluido = Signal(str, str)
    progresso = Signal(str)

    def __init__(
        self,
        python_pyinstaller,
        caminho_projeto,
        config,
        hidden_imports=None,
        parent=None,
        analysis_paths=None,
    ):
        super().__init__(parent)
        self._python = python_pyinstaller
        self._raiz = caminho_projeto
        self._config = dict(config)
        self._hidden = list(hidden_imports or [])
        self._analysis_paths = list(analysis_paths or [])

    def parar(self):
        """Marca cancelamento para que o chamador não inicie PyInstaller."""
        self.requestInterruption()

    def run(self):
        try:
            caminho = gerar_spec(
                self._python,
                self._raiz,
                self._config,
                self._hidden,
                self._analysis_paths,
                self.progresso.emit,
            )
            self.concluido.emit(caminho, "")
        except Exception as exc:
            log.erro(_ARQ, "GerarSpecThread.run", str(exc))
            self.concluido.emit("", str(exc))
