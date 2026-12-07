# 📁 _MOTORES_.BUSCAS/busca_comandos.py
# coding: utf-8
from .modelo_resultado import ResultadoBusca, TipoBusca
from _NUCLEO_.contratos import CapabilityUnavailable

def _cmd(titulo: str, icone: str, acao) -> ResultadoBusca:
    return ResultadoBusca(

        tipo=TipoBusca.COMANDO,
        titulo=titulo,
        subtitulo="comando",
        icone=icone,
        acao=acao,
    )

def _executar(host, comando: str):
    executar = getattr(host, "execute_command", None)
    if not callable(executar):
        resultado = CapabilityUnavailable(
            "execute_command", "O núcleo não disponibilizou a paleta de comandos."
        )
    else:
        resultado = executar(comando)
    if isinstance(resultado, CapabilityUnavailable):
        exibir = getattr(host, "show_status", None)
        if callable(exibir):
            exibir(resultado.message, 5000)
    return resultado


def buscar_comandos(termo: str, host) -> list[ResultadoBusca]:
    todos = [
        _cmd("Salvar arquivo",       "fa5s.save",          lambda: _executar(host, "save")),
        _cmd("Novo arquivo",         "fa5s.plus",           lambda: _executar(host, "new_file")),
        _cmd("Abrir arquivo…",       "fa5s.file-import",    lambda: _executar(host, "open_file")),
        _cmd("Abrir projeto…",       "fa5s.folder-open",    lambda: _executar(host, "open_project")),
        _cmd("Novo projeto…",        "fa5s.folder-plus",    lambda: _executar(host, "new_project")),
        _cmd("Fechar aba",           "fa5s.times",          lambda: _executar(host, "close_tab")),
        _cmd("Executar arquivo",     "fa5s.play",           lambda: _executar(host, "run_file")),
        _cmd("Novo terminal",        "fa5s.terminal",       lambda: _executar(host, "new_terminal")),
        _cmd("Aumentar fonte",       "fa5s.search-plus",    lambda: _executar(host, "increase_font")),
        _cmd("Diminuir fonte",       "fa5s.search-minus",   lambda: _executar(host, "decrease_font")),
        _cmd("Tela cheia",           "fa5s.expand",         lambda: _executar(host, "fullscreen")),
        _cmd("Desfazer",             "fa5s.undo",           lambda: _executar(host, "undo")),
        _cmd("Refazer",              "fa5s.redo",           lambda: _executar(host, "redo")),
        _cmd("Comentar/descomentar", "fa5s.code",           lambda: _executar(host, "comment")),
        _cmd("Formatar documento",   "fa5s.align-left",     lambda: _executar(host, "format")),
        _cmd("Ir para linha…",       "fa5s.level-down-alt", lambda: _executar(host, "go_to_line")),
    ]

    filtro = termo.lstrip(">").strip().lower()
    if not filtro:

        return todos

    return [c for c in todos if filtro in c.titulo.lower()]
