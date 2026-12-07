"""Ajuda do contêiner inferior esquerdo da janela principal."""

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.ajuda.atalhos import tecla_de


def texto() -> str:
    verde = tema_global().cor("grafo.no_texto", "#4ec994")
    atalho = tecla_de("ide::AlternarPainelGit")
    return f"""
<h3 style='color:{verde}'>Painéis inferiores</h3>
<p>Use as abas para alternar entre os painéis disponíveis nesta sessão.</p>
<ul>
  <li><b>Git</b> — alterações, histórico e operações do repositório.</li>
  <li><b>Executável</b> — configuração do executável do projeto.</li>
  <li><b>HenTree</b> — navegação pelos dados da pasta .hen.</li>
  <li><b>SAC</b> — análise e documentação local do projeto.</li>
</ul>
<p>A lista varia conforme os motores ativos e disponíveis. A aba <b>Saída</b>
fica no painel de terminais, não neste contêiner.</p>
<p><b>Mostrar/ocultar o contêiner:</b> <code>{atalho}</code></p>
"""
