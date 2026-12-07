"""Ajuda do PainelIA / Sage."""

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.ajuda.atalhos import tecla_de


def texto() -> str:
    verde = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("ide::AlternarPainelIA")
    return f"""
<h3 style='color:{verde}'>Assistente de IA</h3>
<ul>
  <li>Envie uma mensagem para conversar sobre o projeto.</li>
  <li>Use os controles para anexar contexto, iniciar uma conversa, exportar
      o chat ou abrir as configurações.</li>
  <li>As perguntas rápidas ajudam a iniciar tarefas comuns.</li>
</ul>
<p><b>Mostrar/ocultar o painel:</b> <code>{atalho}</code></p>
"""
