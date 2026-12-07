from pathlib import Path


_CONTEUDO_GITIGNORE_PADRAO = (
    "__pycache__/\n"
    "*.py[cod]\n"
    ".venv/\n"
    "venv/\n"
    "env/\n"
    ".env\n"
    ".hen/\n"
    "*.db\n"
    "*.db-journal\n"
    "*.db-wal\n"
    "*.db-shm\n"
    "*.log\n"
    "dist/\n"
    "build/\n"
    ".idea/\n"
    ".vscode/\n"
)


def garantir_gitignore(pasta: str) -> bool:
    """Cria um .gitignore padrão apenas quando ainda não existe."""
    caminho = Path(pasta) / ".gitignore"
    try:
        with caminho.open("x", encoding="utf-8", newline="\n") as arquivo:
            arquivo.write(_CONTEUDO_GITIGNORE_PADRAO)
    except FileExistsError:
        if caminho.is_file():
            return False
        raise IsADirectoryError(
            f"O caminho de .gitignore não é um arquivo: {caminho}"
        )
    return True
