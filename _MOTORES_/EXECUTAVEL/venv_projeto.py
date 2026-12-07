"""Localiza o interpretador virtual do projeto selecionado."""
from __future__ import annotations

import subprocess
from pathlib import Path
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console


def achar_python_projeto(caminho_projeto: str) -> str | None:
    raiz = Path(caminho_projeto).resolve()
    candidatos = (
        raiz / ".venv" / "Scripts" / "python.exe",
        raiz / ".venv" / "bin" / "python",
        raiz / "venv" / "Scripts" / "python.exe",
        raiz / "venv" / "bin" / "python",
    )
    for candidato in candidatos:
        if candidato.is_file():
            return str(candidato)
    return None


def python_tem_pyinstaller(python_exe: str | None) -> bool:
    """Verifica PyInstaller no ambiente indicado, sem importar no processo da IDE."""
    if not python_exe or not Path(python_exe).is_file():
        return False
    try:
        resultado = subprocess.run(
            [
                python_exe,
                "-c",
                "import importlib.util, sys; "
                "sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            **opcoes_processo_sem_console(capturar_saida=True),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return resultado.returncode == 0


def resolver_python_pyinstaller(
    python_projeto: str | None, python_compartilhado: str | None = None
) -> tuple[str | None, bool]:
    """Retorna (interpretador, precisa_instalar), priorizando projeto e compartilhada."""
    for python in (python_projeto, python_compartilhado):
        if python_tem_pyinstaller(python):
            return python, False
    return python_projeto, bool(python_projeto)


def comando_instalacao_pyinstaller(python_projeto: str) -> list[str]:
    """Instala as ferramentas de build somente na venv do projeto."""
    return [
        python_projeto,
        "-m",
        "pip",
        "install",
        "-q",
        "pyinstaller",
        "pyinstaller-versionfile",
    ]


def comando_execucao_pyinstaller(
    python_exe: str, caminho_spec: str, distpath: str, workpath: str
) -> list[str]:
    """Executa PyInstaller com o mesmo interpretador onde foi localizado."""
    return [
        python_exe,
        "-m",
        "PyInstaller",
        caminho_spec,
        "--noconfirm",
        "--distpath",
        distpath,
        "--workpath",
        workpath,
    ]
