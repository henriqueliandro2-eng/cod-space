"""Ajuda da árvore de símbolos e tarefas do Outline."""

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.ajuda.atalhos import tecla_de


def texto() -> str:
    verde = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("outline::AlternarFoco")
    return f"""
<h3 style='color:{verde}'>Outline</h3>
<ul>
  <li>Veja símbolos e estruturas do arquivo atual em forma de árvore.</li>
  <li>Use os controles superiores para alternar entre Outline e tarefas.</li>
  <li>Digite na busca da IDE para filtrar ou localizar itens; clique em um
      resultado para navegar até o trecho correspondente.</li>
  <li>Arquivos .hen também podem exibir uma barra de formatação contextual.</li>
</ul>
<p><b>Alternar/focar o Outline:</b> <code>{atalho}</code></p>
"""
