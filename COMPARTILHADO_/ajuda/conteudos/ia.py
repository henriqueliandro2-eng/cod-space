"""Ajuda do painel de Inteligência Artificial."""

from COMPARTILHADO_.ajuda.atalhos import tecla_de
from CONFIGURA_.gerenciador_tema import tema_global


def texto() -> str:
    destaque = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("ide::AlternarPainelIA")
    return f"""
<h3 style='color:{destaque}'>Painel de IA</h3>
<ul>
<li>Converse sobre o projeto e peça ajuda com o código.</li>
<li>Use os controles do chat para anexar arquivos, revisar ou exportar a conversa.</li>
<li>O painel só abre quando o motor de IA está ativo no perfil.</li>
</ul>
<p>Atalho do painel: <code>{atalho}</code></p>
"""
