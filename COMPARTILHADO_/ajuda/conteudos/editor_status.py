"""Ajuda dos indicadores na barra de status do editor."""

from COMPARTILHADO_.ajuda.atalhos import tecla_de
from CONFIGURA_.gerenciador_tema import tema_global


def texto() -> str:
    destaque = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("ide::AlternarEditor")
    return f"""
<h3 style='color:{destaque}'>Barra de status do editor</h3>
<ul>
<li><b>●</b> — arquivo modificado e ainda não salvo</li>
<li><b>Linha e coluna</b> — posição atual do cursor</li>
<li><b>Linhas e caracteres</b> — total do arquivo e seleção atual</li>
<li><b>LF/CRLF, UTF-8, tipo e tamanho</b> — metadados do arquivo</li>
<li><b>Diff</b> — compara o buffer com a versão Git</li>
</ul>
<p>Atalho do painel: <code>{atalho}</code></p>
"""
