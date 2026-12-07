"""Aplicação de paleta CONFIGURA_ em widgets com estilos locais."""
from __future__ import annotations

import re


def _cor(tema, caminho: str, fallback: str) -> str:
    obter = getattr(tema, "cor", None)
    if callable(obter):
        return str(obter(caminho, fallback))
    atual = tema if isinstance(tema, dict) else {}
    for parte in caminho.split("."):
        atual = atual.get(parte, {}) if isinstance(atual, dict) else {}
    return str(atual) if isinstance(atual, str) else fallback


def paleta_widgets(tema) -> dict[str, str]:
    texto = _cor(tema, "interface.texto", "#e0e0e0")
    fraco = _cor(tema, "interface.texto_fraco", "#888888")
    fundo = _cor(tema, "interface.fundo", "#070706")
    painel = _cor(tema, "interface.fundo_painel", "#0d0d0d")
    entrada = _cor(tema, "interface.inputs", painel)
    borda = _cor(tema, "interface.borda", "#343b45")
    hover = _cor(tema, "interface.fundo_item_hover", "#1a2e1a")
    selecionado = _cor(
        tema, "interface.fundo_item_selecionado", "#264f78"
    )
    acento = _cor(
        tema,
        "interface.botao_run_fundo",
        _cor(tema, "interface.botao_padrao_fundo", "#4ec994"),
    )
    acento_hover = _cor(
        tema, "interface.botao_run_hover", "#6fae6f"
    )
    aviso = _cor(tema, "editor.aviso", acento_hover)
    erro = _cor(tema, "editor.erro", acento_hover)
    sucesso = _cor(tema, "editor.sucesso", acento)
    return {
        "texto": texto,
        "texto_fraco": fraco,
        "fundo": fundo,
        "painel": painel,
        "entrada": entrada,
        "borda": borda,
        "hover": hover,
        "selecionado": selecionado,
        "acento": acento,
        "acento_hover": acento_hover,
        "aviso": aviso,
        "erro": erro,
        "sucesso": sucesso,
    }


def recolorizar_stylesheet(stylesheet: str, paleta: dict[str, str]) -> str:
    """Substitui somente as cores fixas usadas pelos painéis Git antigos."""
    substituicoes = {
        "#0d0d0d": paleta["painel"],
        "#0d1117": paleta["painel"],
        "#161b22": paleta["painel"],
        "#0d1a0d": paleta["painel"],
        "#25170d": paleta["painel"],
        "#1a1200": paleta["painel"],
        "#0a0a0a": paleta["entrada"],
        "#0a140a": paleta["entrada"],
        "#0a1a0a": paleta["entrada"],
        "#0a1f0a": paleta["entrada"],
        "#050d05": paleta["fundo"],
        "#000000": paleta["fundo"],
        "#111418": paleta["painel"],
        "#15191f": paleta["painel"],
        "#0f1f0f": paleta["painel"],
        "#111": paleta["painel"],
        "#13251d": paleta["painel"],
        "#c9d1d9": paleta["texto"],
        "#d0d0d0": paleta["texto"],
        "#e0e0e0": paleta["texto"],
        "#484f58": paleta["texto_fraco"],
        "#4a5a4a": paleta["texto_fraco"],
        "#555555": paleta["texto_fraco"],
        "#555": paleta["texto_fraco"],
        "#607060": paleta["texto_fraco"],
        "#8a9a8a": paleta["texto_fraco"],
        "#626a73": paleta["texto_fraco"],
        "#666666": paleta["texto_fraco"],
        "#666": paleta["texto_fraco"],
        "#777777": paleta["texto_fraco"],
        "#777": paleta["texto_fraco"],
        "#888888": paleta["texto_fraco"],
        "#888": paleta["texto_fraco"],
        "#999999": paleta["texto_fraco"],
        "#999": paleta["texto_fraco"],
        "#4ec994": paleta["acento"],
        "#4a7a4a": paleta["acento_hover"],
        "#6ef0b4": paleta["acento_hover"],
        "#6fae6f": paleta["acento_hover"],
        "#98e698": paleta["acento_hover"],
        "#98c379": paleta["acento"],
        "#1a3a1a": paleta["borda"],
        "#3a6a3a": paleta["borda"],
        "#252a30": paleta["borda"],
        "#252525": paleta["borda"],
        "#21262d": paleta["borda"],
        "#704a20": paleta["borda"],
        "#2a2000": paleta["borda"],
        "#2a2a2a": paleta["borda"],
        "#1a1a1a": paleta["borda"],
        "#222": paleta["borda"],
        "#444": paleta["texto_fraco"],
        "#333": paleta["borda"],
        "#1a2a1a": paleta["hover"],
        "#1c2128": paleta["hover"],
        "#1a2e1a": paleta["hover"],
        "#1a2a3a": paleta["hover"],
        "#16321a": paleta["hover"],
        "#1e3a50": paleta["hover"],
        "#1e4523": paleta["hover"],
        "#1a3550": paleta["hover"],
        "#1e3a5f": paleta["hover"],
        "#1f3d1f": paleta["hover"],
        "#264f28": paleta["selecionado"],
        "#264f78": paleta["selecionado"],
        "#e5c07b": paleta["aviso"],
        "#f0c27b": paleta["aviso"],
        "#b08020": paleta["aviso"],
        "#e06c75": paleta["erro"],
        "#e6a0a0": paleta["erro"],
        "#cc4444": paleta["erro"],
        "#ff6060": paleta["erro"],
        "#3a0a0a": paleta["painel"],
        "#5a1a1a": paleta["borda"],
        "#5a1010": paleta["hover"],
    }
    padrao = re.compile(
        "|".join(
            re.escape(cor)
            for cor in sorted(substituicoes, key=len, reverse=True)
        ),
        flags=re.IGNORECASE,
    )
    return padrao.sub(
        lambda match: substituicoes[match.group(0).lower()],
        stylesheet or "",
    )


def checkbox_stylesheet(paleta: dict[str, str]) -> str:
    return (
        "QCheckBox { color: %(texto)s; background: transparent; spacing: 6px; }"
        "QCheckBox::indicator { width: 14px; height: 14px;"
        " border: 1px solid %(acento_hover)s; border-radius: 3px;"
        " background: %(entrada)s; }"
        "QCheckBox::indicator:hover { border: 2px solid %(acento)s;"
        " background: %(hover)s; }"
        "QCheckBox::indicator:checked { border: 1px solid %(acento)s;"
        " background: %(acento)s; }"
        "QCheckBox:disabled { color: %(texto_fraco)s; }"
    ) % paleta


def aplicar_tema_widget_tree(root, tema) -> None:
    """Reaplica cores em estilos inline sem descartar geometria ou espaçamentos."""
    from PySide6.QtWidgets import QCheckBox, QWidget

    paleta = paleta_widgets(tema)
    widgets = [root, *root.findChildren(QWidget)]
    for widget in widgets:
        atual = widget.styleSheet() or ""
        base = widget.property("_hen_tema_estilo_base")
        if base is None:
            widget.setProperty("_hen_tema_estilo_base", atual)
            base = atual
        novo = recolorizar_stylesheet(str(base), paleta)
        if isinstance(widget, QCheckBox):
            novo += checkbox_stylesheet(paleta)
        if novo != atual:
            widget.setStyleSheet(novo)
