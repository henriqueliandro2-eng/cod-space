"""Modelo independente de Qt para a árvore de arquivos dos novos projetos."""

from __future__ import annotations

from copy import deepcopy
from typing import Callable


class ArvoreTemplates:
    """Mantém templates hierárquicos e suas operações de edição."""

    def __init__(self, templates: list[dict] | None = None):
        self._itens = deepcopy(templates or [])

    def dados(self) -> list[dict]:
        return deepcopy(self._itens)

    def obter(self, caminho: tuple[int, ...]) -> dict:
        return deepcopy(self._item(caminho))

    def _item(self, caminho: tuple[int, ...]) -> dict:
        if not caminho:
            raise ValueError("O caminho precisa apontar para um item.")
        itens = self._itens
        item = None
        for indice in caminho:
            if indice < 0 or indice >= len(itens):
                raise IndexError("Caminho de template inválido.")
            item = itens[indice]
            itens = item.get("filhos", []) if item.get("tipo") == "pasta" else []
        return item

    def _lista_pai(self, caminho_pai: tuple[int, ...]) -> list[dict]:
        itens = self._itens
        for indice in caminho_pai:
            if indice < 0 or indice >= len(itens):
                raise IndexError("Caminho de pasta inválido.")
            pasta = itens[indice]
            if pasta.get("tipo") != "pasta":
                raise ValueError("Só é possível criar itens dentro de uma pasta.")
            itens = pasta.setdefault("filhos", [])
        return itens

    def adicionar_arquivo(
        self,
        caminho_pasta: tuple[int, ...] = (),
        *,
        nome: str = "novo_arquivo",
        ext: str = ".py",
        conteudo: str = "",
    ) -> tuple[int, ...]:
        itens = self._lista_pai(caminho_pasta)
        itens.append({
            "tipo": "arquivo",
            "nome": nome,
            "ext": ext,
            "conteudo": conteudo,
        })
        return caminho_pasta + (len(itens) - 1,)

    def adicionar_pasta(
        self,
        caminho_pasta: tuple[int, ...] = (),
        *,
        nome: str = "nova_pasta",
    ) -> tuple[int, ...]:
        itens = self._lista_pai(caminho_pasta)
        itens.append({"tipo": "pasta", "nome": nome, "filhos": []})
        return caminho_pasta + (len(itens) - 1,)

    def atualizar(self, caminho: tuple[int, ...], **valores) -> None:
        item = self._item(caminho)
        if item.get("tipo") == "pasta":
            permitidos = {"nome"}
        else:
            permitidos = {"nome", "ext", "conteudo"}
        desconhecidos = set(valores) - permitidos
        if desconhecidos:
            raise ValueError(
                "Campos não editáveis: " + ", ".join(sorted(desconhecidos))
            )
        item.update(valores)

    def remover(self, caminho: tuple[int, ...]) -> dict:
        if not caminho:
            raise ValueError("O caminho precisa apontar para um item.")
        itens = self._lista_pai(caminho[:-1])
        indice = caminho[-1]
        if indice < 0 or indice >= len(itens):
            raise IndexError("Caminho de template inválido.")
        return itens.pop(indice)

    def salvar(self, funcao_salvar: Callable[[list[dict]], None]) -> None:
        """Entrega uma cópia ao gravador versionado existente."""
        funcao_salvar(self.dados())


def aplicar_edicao_modal(
    arvore: ArvoreTemplates,
    caminho: tuple[int, ...],
    *,
    nome: str,
    ext: str,
    conteudo: str,
) -> None:
    """Aplica os valores confirmados no modal de edição de arquivo."""
    item = arvore.obter(caminho)
    if item.get("tipo") != "arquivo":
        raise ValueError("O modal de conteúdo só edita arquivos.")
    arvore.atualizar(
        caminho,
        nome=nome.strip(),
        ext=ext.strip(),
        conteudo=conteudo,
    )
