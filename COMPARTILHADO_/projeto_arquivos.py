import json
import re
from pathlib import Path

from .gitignore_projeto import garantir_gitignore


_PADRAO_MARCADOR_TEMPLATE = re.compile(r"\{\{(nome|descricao)\}\}")
_LIMITE_DESCRICAO_GITHUB = 350

_CONTEUDO_CORPO_MAIN = (
    "def main():\n"
    '    print("Olá, mundo!")\n\n\n'
    "if __name__ == \"__main__\":\n"
    "    main()\n"
)
_CONTEUDO_MAIN_PADRAO = "# 📁 main.py\n\n\n" + _CONTEUDO_CORPO_MAIN


def localizar_readme(pasta_projeto: str) -> Path | None:
    """Localiza README na raiz, independentemente da extensão."""
    raiz = Path(pasta_projeto)
    if not raiz.is_dir():
        return None

    for caminho in raiz.iterdir():
        nome = caminho.name.casefold()
        if caminho.is_file() and (nome == "readme" or nome.startswith("readme.")):
            return caminho
    return None


def sugerir_nome_diretorio(nome_projeto: str) -> str:
    """Gera um nome de pasta seguro e editável a partir do nome do projeto."""
    nome = str(nome_projeto or "").strip()
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", nome)
    nome = re.sub(r"\s+", "_", nome)
    nome = re.sub(r"_+", "_", nome).strip(" ._")
    if nome.split(".", 1)[0].upper() in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        nome = f"_{nome}"
    return nome


def nome_diretorio_valido(nome: str) -> bool:
    """Aceita somente um nome de pasta, sem caracteres inválidos no Windows."""
    nome = str(nome or "")
    reservados = {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
    return bool(
        nome
        and nome not in {".", ".."}
        and not any(caractere in nome for caractere in '<>:"/\\|?*')
        and not any(ord(caractere) < 32 for caractere in nome)
        and nome == nome.rstrip(" .")
        and nome.split(".", 1)[0].upper() not in reservados
    )


def salvar_metadados_projeto(
    pasta_projeto: str,
    nome: str,
    descricao: str = "",
) -> Path:
    """Persiste os dados usados nos templates e na criação do repositório."""
    caminho = Path(pasta_projeto) / ".hen" / "projeto.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    dados = {
        "nome": str(nome or "").strip(),
        "descricao": str(descricao or "").strip(),
    }
    try:
        temporario.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporario.replace(caminho)
    finally:
        if temporario.exists():
            temporario.unlink()
    return caminho


def ler_metadados_projeto(pasta_projeto: str) -> dict[str, str]:
    """Lê metadados locais do projeto; retorna vazio para projetos antigos."""
    caminho = Path(pasta_projeto) / ".hen" / "projeto.json"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(dados, dict):
        return {}
    return {
        "nome": str(dados.get("nome") or "").strip(),
        "descricao": str(dados.get("descricao") or "").strip(),
    }


def sugerir_descricao_repositorio(pasta_projeto: str) -> str:
    """Prefere a descrição salva; em projetos antigos, usa prosa do README."""
    metadados = ler_metadados_projeto(pasta_projeto)
    descricao = metadados.get("descricao", "")
    if descricao:
        return _limitar_descricao(descricao)

    readme = localizar_readme(pasta_projeto)
    if readme is None:
        return ""
    try:
        texto = readme.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""

    titulo_readme = ""
    candidato_curto = ""
    em_bloco_codigo = False
    for bloco in re.split(r"\n\s*\n", texto):
        linhas = []
        for linha in bloco.splitlines():
            linha = linha.strip()
            if linha.startswith(("```", "~~~")):
                em_bloco_codigo = not em_bloco_codigo
                continue
            if not linha or em_bloco_codigo:
                continue
            if linha.startswith("#"):
                if not titulo_readme:
                    titulo_readme = linha.lstrip("#").strip()
                continue
            if linha.startswith(("![", "[![", "<img", "<!--")):
                continue
            linha = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", linha)
            linha = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", linha)
            linha = re.sub(r"<[^>]*>", "", linha)
            linha = re.sub(r"`([^`]*)`", r"\1", linha)
            linha = re.sub(r"[*_~]+", "", linha)
            linha = re.sub(r"^\s*[>*-]\s*", "", linha)
            if linha:
                linhas.append(linha)
        candidato = " ".join(linhas).strip()
        if candidato:
            if not candidato_curto:
                candidato_curto = candidato
            if len(candidato) > 80 or re.search(r"[.!?]", candidato):
                return _limitar_descricao(candidato)

    return _limitar_descricao(candidato_curto or titulo_readme)


def _limitar_descricao(texto: str) -> str:
    texto = " ".join(str(texto or "").split())
    if len(texto) <= _LIMITE_DESCRICAO_GITHUB:
        return texto
    prefixo = texto[: _LIMITE_DESCRICAO_GITHUB - 1]
    if " " in prefixo:
        prefixo = prefixo.rsplit(" ", 1)[0]
    return prefixo.rstrip(" ,;:-") + "…"


def _validar_templates(templates: list[dict]) -> None:
    caminhos: dict[str, str] = {}

    def registrar(caminho: str, tipo: str) -> None:
        chave = caminho.casefold()
        partes = chave.split("/")
        for indice in range(1, len(partes)):
            pai = "/".join(partes[:indice])
            if caminhos.get(pai) == "arquivo":
                raise ValueError(
                    f"Existe um arquivo onde deveria haver uma pasta: {pai}"
                )
        if chave in caminhos:
            raise ValueError(f"Há mais de um item com o caminho: {caminho}")
        if tipo == "arquivo" and any(
            existente.startswith(chave + "/") for existente in caminhos
        ):
            raise ValueError(
                f"Existe uma pasta com o mesmo nome do arquivo: {caminho}"
            )
        caminhos[chave] = tipo

    def percorrer(itens: list[dict], pasta: str = "") -> None:
        for item in itens:
            if not isinstance(item, dict):
                raise ValueError("O template contém um item inválido.")

            nome = str(item.get("nome", "")).strip()
            if (
                not nome
                or nome in {".", ".."}
                or "/" in nome
                or "\\" in nome
                or "\0" in nome
            ):
                raise ValueError(f"Nome de arquivo ou pasta inválido: {nome!r}")

            relativo = f"{pasta}/{nome}" if pasta else nome
            if item.get("tipo") == "pasta":
                registrar(relativo, "pasta")
                filhos = item.get("filhos", [])
                if not isinstance(filhos, list):
                    raise ValueError(f"A pasta {nome!r} contém uma lista inválida.")
                percorrer(filhos, relativo)
                continue

            extensao = str(item.get("ext", ".py"))
            if (
                extensao
                and (
                    not extensao.startswith(".")
                    or "/" in extensao
                    or "\\" in extensao
                    or "\0" in extensao
                    or extensao in {".", ".."}
                )
            ):
                raise ValueError(f"Extensão inválida no arquivo {nome!r}.")
            conteudo = item.get("conteudo", "")
            if not isinstance(conteudo, str):
                raise ValueError(f"O conteúdo de {nome!r} precisa ser texto.")
            registrar(relativo + extensao, "arquivo")

    if not isinstance(templates, list):
        raise ValueError("A lista de arquivos do template é inválida.")
    percorrer(templates)


def criar_arquivos_projeto(
    pasta_projeto: str,
    templates: list[dict],
    valores_template: dict[str, str] | None = None,
) -> str:
    """Cria a árvore do template, substitui marcadores e retorna o primeiro Python."""
    _validar_templates(templates)
    valores_template = valores_template or {}
    raiz = Path(pasta_projeto)
    raiz.mkdir(parents=True, exist_ok=True)
    primeiro_py: Path | None = None

    def criar_itens(base: Path, itens: list[dict]) -> None:
        nonlocal primeiro_py
        for item in itens:
            nome = str(item["nome"]).strip()
            if item.get("tipo") == "pasta":
                pasta = base / nome
                pasta.mkdir(parents=True, exist_ok=True)
                criar_itens(pasta, item.get("filhos", []))
                continue

            extensao = str(item.get("ext", ".py"))
            nome_arquivo = nome + extensao
            caminho = base / nome_arquivo

            # Um .gitignore que já existe pertence ao usuário e não é substituído.
            if nome_arquivo.casefold() == ".gitignore" and caminho.exists():
                continue

            conteudo = item.get("conteudo", "")
            conteudo = _PADRAO_MARCADOR_TEMPLATE.sub(
                lambda marcador: valores_template.get(
                    marcador.group(1), marcador.group(0)
                ),
                conteudo,
            )
            with caminho.open("w", encoding="utf-8", newline="") as arquivo:
                if conteudo:
                    arquivo.write(conteudo)
                    if not conteudo.endswith("\n"):
                        arquivo.write("\n")
                elif extensao.casefold() == ".py":
                    arquivo.write(f"# 📁 {nome_arquivo}\n")
                    if primeiro_py is None:
                        arquivo.write(_CONTEUDO_CORPO_MAIN)

            if extensao.casefold() == ".py" and primeiro_py is None:
                primeiro_py = caminho

    criar_itens(raiz, templates)
    garantir_gitignore(str(raiz))

    if primeiro_py is None:
        caminho_main = raiz / "main.py"
        if not caminho_main.exists():
            caminho_main.write_text(_CONTEUDO_MAIN_PADRAO, encoding="utf-8")
        primeiro_py = caminho_main

    return str(primeiro_py)
