"""Ajuda do painel de terminais e da aba de saída."""

from CONFIGURA_.gerenciador_tema import tema_global
from COMPARTILHADO_.ajuda.atalhos import tecla_de


def texto() -> str:
    verde = tema_global().cor("grafo.no_texto", "#4ec994")
    acoes = (
        ("terminal::AlternarVisibilidade", "mostrar/ocultar o painel"),
        ("terminal::NovoTerminal", "criar um terminal"),
        ("terminal::FecharTerminalAtivo", "fechar o terminal ativo"),
        ("terminal::LimparTerminal", "limpar o terminal ativo"),
        (
            "editor::ExecutarCodigo",
            "executar o código do editor (com foco no editor)",
        ),
    )
    atalhos_configurados = [
        (tecla_de(acao), rotulo)
        for acao, rotulo in acoes
    ]
    atalhos = "".join(
        f"<li><code>{tecla}</code> — {rotulo}</li>"
        for tecla, rotulo in atalhos_configurados
        if tecla and tecla != "—"
    )
    return f"""
<h3 style='color:{verde}'>Terminais</h3>
<p>A toolbar reúne execução, parada, novo terminal, depuração e exploradores
de JSON/pacotes/ambiente.</p>
<ul>
  <li><b>Saída</b> — logs e resultados de execução.</li>
  <li>As abas de terminal e ferramentas ficam nesta área; selecione uma aba
      para trabalhar nela.</li>
</ul>
<b>Atalhos configurados:</b>
<ul>{atalhos}</ul>
"""
