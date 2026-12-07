# 📁 CONFIGURA_/gerenciador_templates.py
"""
Salva e carrega os templates de arquivos padrão para novos projetos.
Arquivo: PASTA_APPDATA/templates/templates_projeto.json

Formato de cada template (arquivo):
  { "tipo": "arquivo", "nome": "main", "ext": ".py", "conteudo": "..." }

Formato de template pasta:
  { "tipo": "pasta", "nome": "src", "filhos": [
      { "tipo": "arquivo", "nome": "main", "ext": ".py", "conteudo": "..." }
  ]}

Retrocompatibilidade: entradas sem campo "tipo" são tratadas como "arquivo".
"""
import json
import os
from CONFIGURA_ import PASTA_APPDATA, PASTA_TEMPLATES
from COMPARTILHADO_.APPDATA import appdata

_ARQUIVO = os.path.join(PASTA_TEMPLATES, "templates_projeto.json")
_ARQUIVO_LEGADO = os.path.join(PASTA_APPDATA, "templates_projeto.json")

_PADRAO = [
    {
        "tipo": "arquivo",
        "nome": "main",
        "ext": ".py",
        "conteudo": (
            "# 📁 main.py\n\n\n"
            "def main():\n"
            '    print("Olá, mundo!")\n\n\n'
            'if __name__ == "__main__":\n'
            "    main()\n"
        ),
    },
]

def _normalizar_item(item: dict) -> None:
    """Garante campos obrigatórios em cada entrada (retrocompatibilidade)."""
    item.setdefault("tipo", "arquivo")
    if item["tipo"] == "pasta":
        item.setdefault("filhos", [])
        for filho in item["filhos"]:
            _normalizar_item(filho)
    else:
        if "ext" not in item:
            nome = str(item.get("nome", "")).strip().casefold()
            item["ext"] = "" if nome == ".gitignore" else ".py"
        item.setdefault("conteudo", "")


def _limpar_artefatos_legados(itens: list[dict], raiz: bool = True) -> list[dict]:
    """Remove defaults antigos que eram reinseridos automaticamente."""
    for item in itens:
        if item.get("tipo") == "pasta":
            item["filhos"] = _limpar_artefatos_legados(
                item.get("filhos", []), raiz=False
            )

    possui_gitignore_sem_extensao = any(
        item.get("tipo") != "pasta"
        and str(item.get("nome", "")).strip().casefold() == ".gitignore"
        and str(item.get("ext", "")).strip() == ""
        for item in itens
    )

    resultado = []
    for item in itens:
        nome = str(item.get("nome", "")).strip().casefold()
        extensao = str(item.get("ext", "")).strip().casefold()
        conteudo = str(item.get("conteudo", ""))

        # Versões anteriores sempre acrescentavam este README vazio na raiz.
        if (
            raiz
            and item.get("tipo") != "pasta"
            and nome == "readme"
            and extensao == ".txt"
            and not conteudo.strip()
        ):
            continue

        # Corrige a extensão que "(sem extensão)" ganhava ao recarregar.
        if (
            item.get("tipo") != "pasta"
            and nome == ".gitignore"
            and extensao == ".py"
        ):
            if possui_gitignore_sem_extensao:
                continue
            item["ext"] = ""

        resultado.append(item)

    return resultado


def carregar() -> list[dict]:
    try:
        caminho = appdata.caminho_leitura(
            _ARQUIVO, _ARQUIVO_LEGADO, validar_json=True
        )
        with open(caminho, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if (
            isinstance(dados, dict)
            and dados.get("versao") == 2
            and isinstance(dados.get("templates"), list)
        ):
            templates = dados["templates"]
            for item in templates:
                _normalizar_item(item)

            return templates

        if isinstance(dados, list):
            for item in dados:
                _normalizar_item(item)
            # O formato antigo sempre ganhava README vazio e podia transformar
            # um .gitignore sem extensão em .gitignore.py ao recarregar.
            return _limpar_artefatos_legados(dados)

    except Exception:
        pass

    return [dict(t) for t in _PADRAO]

def salvar(templates: list[dict]) -> None:
    os.makedirs(os.path.dirname(_ARQUIVO), exist_ok=True)
    itens = [dict(item) for item in (templates or [])]
    for item in itens:
        _normalizar_item(item)
    with open(_ARQUIVO, "w", encoding="utf-8") as f:
        json.dump(
            {"versao": 2, "templates": itens},
            f,
            ensure_ascii=False,
            indent=2,
        )
