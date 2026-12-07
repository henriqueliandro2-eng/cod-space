"""Ajuda do navegador integrado."""

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.ajuda.atalhos import tecla_de


def texto() -> str:
    verde = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("navegador::AbrirNavegador")
    return f"""
<h3 style='color:{verde}'>Navegador integrado</h3>
<ul>
  <li>Digite um endereço ou termo de busca na barra superior.</li>
  <li>Use voltar, avançar, recarregar e início para navegar.</li>
  <li>Crie abas, marque favoritos e abra uma sessão anônima pelos controles
      da barra.</li>
</ul>
<p><b>Abrir ou focar o navegador:</b> <code>{atalho}</code></p>
"""
