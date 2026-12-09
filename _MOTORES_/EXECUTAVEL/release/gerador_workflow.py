"""Gera no projeto os arquivos de build necessários ao GitHub Actions."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
from LOG_.log import log
from _MOTORES_.EXECUTAVEL.release.readme_links import (
    CODIGO_ATUALIZADOR_RELEASE,
    normalizar_nome_executavel,
)

_ARQ = "executavel.gerador_workflow"

_BUILD_CI = r'''"""Build Windows do executável; gerado pela hen Basic IDE."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / ".hen" / "release" / "release.json"
DIST = ROOT / "dist"
COPY_METADATA_PACKAGES = __METADATA_PACKAGES__
ADMIN_SCRIPT = "gerador_chaves.py"
ADMIN_MODULE = "gerador_chaves"


def _falhar(mensagem: str, codigo: int = 1) -> None:
    sys.stderr.write(mensagem + "\n")
    raise SystemExit(codigo)


def _proteger_streams() -> None:
    for nome, modo in (("stdout", "w"), ("stderr", "w"), ("stdin", "r")):
        if getattr(sys, nome, None) is None:
            setattr(sys, nome, open(os.devnull, modo, encoding="utf-8", buffering=1))


def _opcoes_processo() -> dict:
    opcoes = {"stdin": subprocess.DEVNULL}
    if sys.stdout is None:
        opcoes["stdout"] = subprocess.DEVNULL
    if sys.stderr is None:
        opcoes["stderr"] = subprocess.DEVNULL
    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        opcoes.update(
            startupinfo=startupinfo,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    return opcoes


def _relativo(valor: str, campo: str) -> Path:
    caminho = Path(str(valor or ""))
    if caminho.is_absolute():
        _falhar(f"{campo} deve ser relativo à pasta do projeto.")
    resolvido = (ROOT / caminho).resolve()
    try:
        resolvido.relative_to(ROOT.resolve())
    except ValueError:
        _falhar(f"{campo} não pode sair da pasta do projeto.")
    if not resolvido.exists():
        _falhar(f"{campo} não existe: {valor}")
    return resolvido


def _destino_seguro(valor: str, campo: str) -> str:
    destino = str(valor or ".").replace("\\", "/").strip()
    caminho = Path(destino)
    if caminho.is_absolute() or ".." in caminho.parts:
        _falhar(f"{campo} não pode sair da pasta do executável.")
    return destino or "."


def _eh_gerador_chaves(caminho: str | Path) -> bool:
    return Path(str(caminho).replace("\\", "/")).name.casefold() == ADMIN_SCRIPT


def _modulo_administrativo(valor: str) -> bool:
    return str(valor).strip().rsplit(".", 1)[-1].casefold() == ADMIN_MODULE


def _modulos_seguros(valores) -> list[str]:
    return sorted({
        nome for valor in valores or []
        if (nome := str(valor).strip()) and not _modulo_administrativo(nome)
    })


def _adicionar_dados(comando: list[str], item: dict) -> None:
    if not isinstance(item, dict) or not item.get("origem"):
        return
    origem = _relativo(item["origem"], "Arquivo de dados")
    destino = PurePosixPath(
        _destino_seguro(item.get("destino"), "Destino dos dados")
    )

    if origem.is_file():
        arquivos = [(origem, destino)]
    elif origem.is_dir():
        arquivos = []
        for arquivo in sorted(origem.rglob("*")):
            if not arquivo.is_file() or _eh_gerador_chaves(arquivo.name):
                continue
            try:
                arquivo_seguro = arquivo.resolve()
                arquivo_seguro.relative_to(ROOT.resolve())
            except ValueError:
                _falhar(f"Arquivo de dados fora do projeto: {arquivo}")
            subcaminho = PurePosixPath(arquivo.relative_to(origem).as_posix())
            arquivos.append((arquivo_seguro, destino / subcaminho))
    else:
        return

    for arquivo, destino_arquivo in arquivos:
        if _eh_gerador_chaves(arquivo.name):
            continue
        comando += [
            "--add-data",
            f"{arquivo};{destino_arquivo.as_posix()}",
        ]


def main() -> None:
    _proteger_streams()
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        _falhar(f"Não foi possível ler release.json: {exc}")

    nome_original = str(config.get("nome") or "").strip()
    if (
        not nome_original
        or nome_original in {".", ".."}
        or any(c in nome_original for c in '<>:"/\\|?*')
        or any(ord(c) < 32 for c in nome_original)
    ):
        _falhar("O nome do executável contém caracteres inválidos.")
    nome = re.sub(r"[^A-Za-z0-9_.-]+", "-", nome_original).strip(".-") or "app"
    entrada = _relativo(config.get("ponto_entrada", "main.py"), "Ponto de entrada")
    if entrada.suffix.lower() != ".py":
        _falhar("O ponto de entrada precisa ser um arquivo .py.")
    if _eh_gerador_chaves(entrada.name):
        _falhar("gerador_chaves.py é administrativo e não pode ser o ponto de entrada.")

    comando = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--name", nome, "--distpath", str(DIST),
              "--workpath", str(ROOT / ".hen" / "release" / "build" / "work"),
        "--exclude-module", ADMIN_MODULE,
    ]
    # O release remoto é sempre um executável Windows standalone, sem instalador.
    comando.append("--onefile")
    comando.append("--console" if config.get("console") else "--windowed")
    for pacote in COPY_METADATA_PACKAGES:
        comando += ["--copy-metadata", pacote]
    icone = config.get("icone")
    if icone:
        comando += ["--icon", str(_relativo(icone, "Ícone"))]
    for item in (
        (config.get("add_data", []) or [])
        + (config.get("arquivos_extra", []) or [])
    ):
        _adicionar_dados(comando, item)
    version_file = ROOT / "VERSION"
    if version_file.is_file():
        comando += ["--add-data", f"{version_file};."]
    for item in _modulos_seguros(config.get("hidden_imports", [])):
        comando += ["--hidden-import", item]
    for item in _modulos_seguros(config.get("collect_submodules", [])):
        comando += ["--collect-submodules", item]
    for item in _modulos_seguros(
        [
            *(config.get("collect_all", []) or []),
            *(config.get("extra_deps", []) or []),
        ]
    ):
        comando += ["--collect-all", item]

    versao = str(config.get("versao") or "0.1.0").strip().lstrip("vV")
    versao_partes = versao.replace("-", ".").split(".")
    versao_partes = (versao_partes + ["0", "0", "0"])[:4]
    versao_partes = [parte if parte.isdigit() else "0" for parte in versao_partes]
    pasta_build = ROOT / ".hen" / "release" / "build"
    pasta_build.mkdir(parents=True, exist_ok=True)
    metadata = pasta_build / "versioninfo.yml"
    metadata.write_text(
        "Version: " + ".".join(versao_partes) + "\n"
        + "FileDescription: " + json.dumps(nome, ensure_ascii=False) + "\n"
        + "InternalName: " + json.dumps(nome, ensure_ascii=False) + "\n"
        + "OriginalFilename: " + json.dumps(nome + ".exe", ensure_ascii=False) + "\n"
        + "ProductName: " + json.dumps(nome, ensure_ascii=False) + "\n"
        + "Translation: 1033, 1200\n",
        encoding="utf-8",
    )
    version_file = pasta_build / "versionfile.txt"
    gerador = subprocess.run(
        [sys.executable, "-m", "pyinstaller_versionfile",
         "--metadata-file", str(metadata), "--outfile", str(version_file)],
        cwd=ROOT, check=False, **_opcoes_processo(),
    )
    if gerador.returncode == 0 and version_file.is_file():
        comando += ["--version-file", str(version_file)]

    comando.append(str(entrada))
    concluido = subprocess.run(
        comando, cwd=ROOT, check=False, **_opcoes_processo()
    )
    if concluido.returncode:
        _falhar("PyInstaller falhou.", concluido.returncode)

    artefato = DIST / f"{nome}.exe"
    if not artefato.is_file():
        _falhar(f"Executável não encontrado: {artefato}")
    sys.stdout.write(f"Artefato pronto: {artefato}\n")


if __name__ == "__main__":
    main()
'''


def _versao_python_projeto(caminho_projeto: Path) -> str:
    from _MOTORES_.EXECUTAVEL.venv_projeto import achar_python_projeto
    python = achar_python_projeto(str(caminho_projeto))
    if not python:
        return "3.12"
    try:
        resultado = subprocess.run(
            [python, "-c", "import sys; sys.stdout.write(f'{sys.version_info.major}.{sys.version_info.minor}')"],
            cwd=caminho_projeto, capture_output=True, text=True, timeout=10,
            **opcoes_processo_sem_console(capturar_saida=True),
        )
        if resultado.returncode == 0 and re.fullmatch(r"\d+\.\d+", resultado.stdout.strip()):
            return resultado.stdout.strip()
    except Exception as exc:
        log.aviso(_ARQ, "_versao_python_projeto", str(exc))
    return "3.12"


def gerar_workflow_release(
    caminho_projeto: str,
    config: dict | None = None,
    repositorio_externo: str | None = None,
) -> str:
    raiz = Path(caminho_projeto).resolve()
    from _MOTORES_.EXECUTAVEL.config import (
        garantir_config_build_release,
        obter_arquivo_config_release,
    )

    caminho_config_release = Path(obter_arquivo_config_release(str(raiz)))
    if not caminho_config_release.is_file():
        raise FileNotFoundError(
            "A configuração .hen/release/release.json precisa existir antes "
            "de gerar o workflow."
        )
    config = garantir_config_build_release(str(raiz))
    pasta_release = caminho_config_release.parent
    caminho_ci = pasta_release / "build_ci.py"
    caminho_ci.parent.mkdir(parents=True, exist_ok=True)
    requisitos = config.get("requirements", []) or []
    linhas_requisitos = (
        [str(item).strip() for item in requisitos if str(item).strip()]
        if isinstance(requisitos, list)
        else []
    )
    arquivo_requisitos = pasta_release / "requirements.txt"
    arquivo_requisitos.write_text(
        "\n".join(linhas_requisitos)
        + ("\n" if linhas_requisitos else ""),
        encoding="utf-8",
    )
    from _MOTORES_.EXECUTAVEL.requirements import nomes_distribuicao_requisitos

    metadados = nomes_distribuicao_requisitos(linhas_requisitos)
    build_ci = _BUILD_CI.replace("__METADATA_PACKAGES__", repr(metadados), 1)
    caminho_ci.write_text(build_ci, encoding="utf-8")

    nome_configurado = str(config.get("nome") or "app").strip() or "app"
    nome_executavel = normalizar_nome_executavel(nome_configurado)
    titulo_projeto = str(config.get("nome") or raiz.name).strip() or raiz.name
    artefato = f"dist/{nome_executavel}.exe"
    python_version = _versao_python_projeto(raiz)
    etapas_readme_publico = ""
    if repositorio_externo:
        partes_repo = str(repositorio_externo).split("/")
        if (
            len(partes_repo) != 2
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", partes_repo[0])
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", partes_repo[1])
            or partes_repo[1].endswith(".")
        ):
            raise ValueError("O destino externo deve estar no formato owner/repo válido.")
        credencial_release = "secrets.RELEASE_EXTERN_TOKEN"
        repositorio_release = (
            "          repository: " + json.dumps(str(repositorio_externo)) + "\n"
        )
        caminho_atualizador = pasta_release / "atualizar_readme.py"
        caminho_atualizador.write_text(
            CODIGO_ATUALIZADOR_RELEASE,
            encoding="utf-8",
        )
        etapas_readme_publico = (
            "      - name: Checkout do README público\n"
            "        uses: actions/checkout@v4\n"
            "        with:\n"
            f"          repository: {json.dumps(str(repositorio_externo))}\n"
            "          token: ${{ secrets.RELEASE_EXTERN_TOKEN }}\n"
            "          path: .release-public\n"
            "          fetch-depth: 0\n"
            "          persist-credentials: true\n"
            "      - name: Atualizar e publicar links no README público\n"
            "        shell: pwsh\n"
            "        env:\n"
            "          HEN_RELEASE_TAG: ${{ github.ref_name }}\n"
            f"          HEN_RELEASE_REPOSITORY: {json.dumps(str(repositorio_externo))}\n"
            f"          HEN_RELEASE_EXECUTABLE: {json.dumps(nome_executavel + '.exe')}\n"
            f"          HEN_RELEASE_TITLE: {json.dumps(titulo_projeto)}\n"
            "        run: |\n"
            "          python .hen/release/atualizar_readme.py `\n"
            "            --readme .release-public/README.md `\n"
            "            --repository \"$env:HEN_RELEASE_REPOSITORY\" `\n"
            "            --executable \"$env:HEN_RELEASE_EXECUTABLE\" `\n"
            "            --tag \"$env:HEN_RELEASE_TAG\" `\n"
            "            --title \"$env:HEN_RELEASE_TITLE\"\n"
            "          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
            "          git -C .release-public add -- README.md\n"
            "          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
            "          git -C .release-public diff --cached --quiet\n"
            "          $diffStatus = $LASTEXITCODE\n"
            "          if ($diffStatus -eq 1) {\n"
            "            git -C .release-public config user.name \"github-actions[bot]\"\n"
            "            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
            "            git -C .release-public config user.email \"41898282+github-actions[bot]@users.noreply.github.com\"\n"
            "            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
            "            git -C .release-public commit -m \"docs: update release download links\"\n"
            "            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
            "            $branch = git -C .release-public branch --show-current\n"
            "            if ($LASTEXITCODE -ne 0 -or -not $branch) { throw \"Could not determine public repository branch.\" }\n"
            "            git -C .release-public push origin \"HEAD:$branch\"\n"
            "            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
            "          } elseif ($diffStatus -ne 0) {\n"
            "            exit $diffStatus\n"
            "          }\n"
        )
    else:
        credencial_release = "secrets.GITHUB_TOKEN"
        repositorio_release = ""
    workflow = (
        "name: Build e release do executável\n\n"
        "on:\n"
        "  push:\n"
        "    tags:\n"
        "      - 'v*'\n"
        "  workflow_dispatch:\n\n"
        "permissions:\n"
        "  contents: write\n\n"
        "jobs:\n"
        "  build-windows:\n"
        "    runs-on: windows-latest\n"
        "    steps:\n"
        "      - name: Checkout\n"
        "        uses: actions/checkout@v4\n"
        "      - name: Configurar Python\n"
        "        uses: actions/setup-python@v5\n"
        "        with:\n"
        f"          python-version: {json.dumps(python_version)}\n"
        "      - name: Instalar dependências do projeto\n"
        "        shell: pwsh\n"
        "        run: |\n"
        "          if (Test-Path '.hen/release/requirements.txt') { python -m pip install -r '.hen/release/requirements.txt' }\n"
        "          python -m pip install pyinstaller pyinstaller-versionfile\n"
        "      - name: Gerar executável\n"
        "        run: python .hen/release/build_ci.py\n"
        "      - name: Publicar release\n"
        "        uses: softprops/action-gh-release@v2\n"
        "        with:\n"
        f"          token: ${{{{ {credencial_release} }}}}\n"
        + repositorio_release
        + "          files: " + json.dumps(artefato) + "\n"
        + etapas_readme_publico
    )
    destino = raiz / ".github" / "workflows" / "release-executavel.yml"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(workflow, encoding="utf-8")
    log.ok(_ARQ, "gerar_workflow_release", f"Workflow criado em {destino}")
    return str(destino)
