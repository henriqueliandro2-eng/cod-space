"""Ajuda da área central do editor de código."""

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.ajuda.atalhos import tecla_de


def texto() -> str:
    verde = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("ide::AlternarEditor")
    return f"""
<h3 style='color:{verde}'>Editor de Código</h3>
<ul>
  <li>Abra arquivos em abas e alterne entre elas pela barra superior.</li>
  <li>A calha mostra linhas, alterações Git, avisos e controles de dobramento.</li>
  <li>A barra de status informa posição, seleção, codificação, fim de linha,
      tipo e tamanho do arquivo.</li>
</ul>
<p><b>Focar o editor:</b> <code>{atalho}</code></p>
"""
