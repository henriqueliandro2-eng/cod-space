# 📁 COMPARTILHADO_/_ajuda_/atalhos.py
"""
Helper pra qualquer conteúdo de ajuda mostrar a tecla ATUAL de uma ação,
lendo o atalhos.json na hora — nunca hardcoded. Se o usuário remapear
uma tecla, os textos de ajuda que usam isso já mostram a tecla nova
automaticamente, sem precisar editar nada.

Uso dentro de um `_ajuda_/conteudos/<nome>.py`:

    from COMPARTILHADO_.ajuda.atalhos import tecla_de
    f"<code>{tecla_de('busca::BuscarNoProjeto')}</code>"
"""
from CONFIGURA_ import ARQUIVO_ATALHOS, _ler_json


def tecla_de(acao: str) -> str:
    """
    Devolve a tecla mapeada AGORA para `acao` (ex: 'busca::BuscarNoProjeto'),
    já formatada (ex: 'Ctrl+J'). Devolve '—' se a ação não estiver mapeada
    ou se o atalhos.json não puder ser lido. Usa primeiro o cache do
    GerenciadorAtalhos; lê o arquivo apenas antes de o gerenciador existir.
    """
    try:
        from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos

        gerenciador = GerenciadorAtalhos.instancia_atual()
        if gerenciador is not None:
            return gerenciador.tecla_da_acao(acao)
    except Exception:
        pass

    try:
        from CONFIGURA_.gerenciador_atalhos import GerenciadorAtalhos
        for bloco in _ler_json(ARQUIVO_ATALHOS):
            for tecla, acao_bloco in bloco.get("atalhos", {}).items():
                if acao_bloco == acao:
                    return GerenciadorAtalhos._converter_tecla(tecla)
    except Exception:
        pass

    return "—"
