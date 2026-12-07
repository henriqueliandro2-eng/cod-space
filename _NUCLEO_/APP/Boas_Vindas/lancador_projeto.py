# _NUCLEO_.APP/lancador_projeto.py
"""
Único ponto de lançamento de um projeto em processo separado.
Tanto o main.py (modo boot) quanto o main_window.py (modo dialog)
chamam esta função — ninguém reimplementa o Popen na mão.
"""
import os
import subprocess
import sys
import threading
from pathlib import Path
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console


def _log(func: str, msg: str, erro: bool = False) -> None:
    try:
        from LOG_.log import log
        if erro:
            log.erro("lancador_projeto.py", func, msg)
        else:
            log.info("lancador_projeto.py", func, msg)
    except Exception:
        pass


def _monitorar_saida_processo(processo, comando: list[str]) -> None:
    """Registra encerramentos inesperados sem bloquear a janela que iniciou."""
    try:
        codigo = processo.wait()
    except Exception as exc:
        _log(
            "abrir_projeto_novo_processo",
            f"não foi possível acompanhar o novo processo: {exc!r}; "
            f"comando={comando!r}",
            erro=True,
        )
        return
    if codigo != 0:
        _log(
            "abrir_projeto_novo_processo",
            f"novo processo encerrou com código {codigo}; comando={comando!r}",
            erro=True,
        )


def abrir_projeto_novo_processo(
    caminho: str,
    motores_ativos: tuple[str, ...] | list[str] | None = None,
) -> None:
    """Spawna uma nova instância da IDE já apontando para `caminho`.

    Este caminho é usado apenas para abrir uma janela independente. A
    primeira abertura, partindo do picker de boot, acontece no mesmo processo.
    """
    _log("abrir_projeto_novo_processo", f"início: caminho={caminho}")

    # Em desenvolvimento, o alvo é o interpretador + main.py. Em um bundle
    # PyInstaller, o alvo já é o próprio executável: não existe um main.py
    # executável fora do bundle para ser passado como argumento.
    raiz = str(Path(__file__).resolve().parents[3])
    main_py = os.path.join(raiz, "main.py")
    congelado = getattr(sys, "frozen", False)
    if congelado:
        comando = [sys.executable, f"--projeto={caminho}"]
        diretorio = os.path.dirname(os.path.abspath(sys.executable))
    else:
        comando = [sys.executable, main_py, f"--projeto={caminho}"]
        diretorio = raiz
    ambiente = None
    if not congelado:
        ambiente = os.environ.copy()
        caminhos_python = [
            raiz,
            *(
                item
                for item in ambiente.get("PYTHONPATH", "").split(os.pathsep)
                if item
            ),
        ]
        ambiente["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(caminhos_python))
    if motores_ativos is not None:
        comando.append("--motores-ativos=" + ",".join(motores_ativos))

    _log(
        "abrir_projeto_novo_processo",
        f"comando={comando!r}; cwd={diretorio!r}; "
        f"frozen={getattr(sys, 'frozen', False)!r}",
    )
    try:
        processo = subprocess.Popen(
            comando,
            cwd=diretorio,
            close_fds=True,
            **({"env": ambiente} if ambiente is not None else {}),
            **opcoes_processo_sem_console(),
        )
    except Exception as exc:
        _log(
            "abrir_projeto_novo_processo",
            f"exceção ao lançar novo processo: {exc!r}",
            erro=True,
        )
        raise
    _log(
        "abrir_projeto_novo_processo",
        f"novo processo iniciado: pid={processo.pid}; comando={comando!r}",
    )
    try:
        threading.Thread(
            target=_monitorar_saida_processo,
            args=(processo, comando),
            daemon=True,
            name=f"HenIDEProjeto-{processo.pid}",
        ).start()
    except Exception as exc:
        _log(
            "abrir_projeto_novo_processo",
            f"novo processo iniciado, mas não foi possível monitorar sua saída: "
            f"{exc!r}",
            erro=True,
        )
