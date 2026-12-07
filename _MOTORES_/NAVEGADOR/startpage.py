"""Página inicial local e segura do navegador integrado."""

from __future__ import annotations

import html

from _NUCLEO_.APP.browser_address import is_http_url


def _cards(itens: list[dict]) -> str:
    validos = [
        item for item in itens
        if is_http_url(str(item.get("url", "")))
    ]
    if not validos:
        return '<p class="vazio">Nenhum endereço salvo ainda.</p>'
    return "".join(
        '<a class="card" href="'
        + html.escape(str(item["url"]), quote=True)
        + '"><strong>'
        + html.escape(str(item.get("title") or item["url"]))
        + "</strong><span>"
        + html.escape(str(item["url"]))
        + "</span></a>"
        for item in validos
    )


def gerar_pagina_inicial(
    favoritos: list[dict],
    recentes: list[dict],
    anonima: bool = False,
) -> str:
    """Mostra dados locais e não inclui formulário nem serviço de pesquisa."""
    aviso = (
        '<p class="privado">Esta aba não salva histórico, sessão, cookies '
        "ou downloads.</p>"
        if anonima
        else ""
    )
    cards_recentes = _cards([] if anonima else recentes)
    return f"""<!doctype html>
<html lang="pt-br">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Navegador</title>
<style>
body{{margin:0;padding:36px;font:14px system-ui;background:#101714;color:#e8f2ec}}
main{{max-width:880px;margin:auto}}h1{{font-size:24px;margin:0 0 6px}}
p{{color:#aabbb0}}section{{margin-top:28px}}h2{{font-size:15px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:9px}}
.card{{display:flex;flex-direction:column;gap:6px;padding:12px;border-radius:8px;
background:#1b2821;color:inherit;text-decoration:none;border:1px solid #30453a}}
.card:hover{{border-color:#83bb98}}.card span{{font-size:11px;color:#aabbb0;
overflow-wrap:anywhere}}.vazio{{padding:12px;border:1px dashed #52675a}}
.privado{{padding:10px;border:1px solid #b18a4a;border-radius:6px}}
</style>
<main><h1>Navegador</h1><p>Favoritos e páginas recentes</p>{aviso}
<section><h2>Favoritos</h2><div class="grid">{_cards(favoritos)}</div></section>
<section><h2>Recentes</h2><div class="grid">{cards_recentes}</div></section>
</main></html>"""
