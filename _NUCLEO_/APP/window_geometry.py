"""Geometria de janelas e proporções de splitter sem dependência de display."""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterable, Sequence


def _rect_values(rect) -> tuple[int, int, int, int]:
    """Converte QRect ou (x, y, largura, altura) para uma tupla simples."""
    if all(hasattr(rect, name) for name in ("x", "y", "width", "height")):
        values = (rect.x(), rect.y(), rect.width(), rect.height())
    else:
        values = tuple(rect)
    if len(values) != 4:
        raise ValueError("A área disponível deve conter x, y, largura e altura.")
    x, y, width, height = (int(value) for value in values)
    if width <= 0 or height <= 0:
        raise ValueError("A área disponível deve ter dimensões positivas.")
    return x, y, width, height


def geometria_responsiva(
    area_disponivel,
    fracao: float = 0.92,
) -> tuple[int, int, int, int]:
    """Retorna uma geometria centralizada proporcional à área útil do monitor."""
    x, y, width, height = _rect_values(area_disponivel)
    fracao = float(fracao)
    if not math.isfinite(fracao) or not 0 < fracao <= 1:
        raise ValueError("A fração da janela deve estar entre 0 e 1.")
    largura = max(1, min(width, round(width * fracao)))
    altura = max(1, min(height, round(height * fracao)))
    return (
        x + (width - largura) // 2,
        y + (height - altura) // 2,
        largura,
        altura,
    )


def geometria_monitor_responsiva(
    monitor,
    fracao: float = 0.92,
) -> tuple[int, int, int, int]:
    """Calcula a geometria usando a área útil real de um monitor Qt."""
    obter_area = getattr(monitor, "availableGeometry", None)
    if not callable(obter_area):
        raise TypeError("O monitor precisa expor availableGeometry().")
    return geometria_responsiva(obter_area(), fracao)


def tamanhos_splitter_proporcionais(
    total: int,
    proporcoes: Sequence[float],
) -> list[int]:
    """Divide uma dimensão em segmentos proporcionais, preservando a soma."""
    total = int(total)
    pesos = [float(peso) for peso in proporcoes]
    if total <= 0 or not pesos:
        return []
    if any(not math.isfinite(peso) or peso <= 0 for peso in pesos):
        raise ValueError("As proporções devem ser números positivos.")
    soma = sum(pesos)
    tamanhos = [round(total * peso / soma) for peso in pesos]
    tamanhos[-1] += total - sum(tamanhos)
    return tamanhos


def layout_inicia_maximizado(
    layout: dict | None,
    nomes_monitores: Iterable[str],
) -> bool:
    """Só restaura janela normal para maximizado=false em monitor existente."""
    if not isinstance(layout, dict) or layout.get("maximizado") is not False:
        return True
    monitor = layout.get("monitor")
    validos = {str(nome) for nome in nomes_monitores if nome}
    return not (isinstance(monitor, str) and monitor in validos)


def ler_layout_salvo() -> dict:
    """Lê o estado visual sem impedir a abertura se o arquivo estiver inválido."""
    try:
        from CONFIGURA_ import ARQUIVO_LAYOUT, PASTA_APPDATA
        from COMPARTILHADO_.APPDATA import appdata

        caminho = appdata.caminho_leitura(
            ARQUIVO_LAYOUT,
            os.path.join(PASTA_APPDATA, "layout.json"),
            validar_json=True,
        )
        with open(caminho, encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def preparar_janela_adaptativa(janela) -> bool:
    """Define a geometria inicial e guarda a decisão de maximização."""
    from PySide6.QtWidgets import QApplication
    from CONFIGURA_ import GEOMETRIA_APP

    layout = ler_layout_salvo()
    app = QApplication.instance()
    monitores = list(app.screens()) if app is not None else []
    nomes = [screen.name() for screen in monitores]
    maximizada = layout_inicia_maximizado(layout, nomes)

    monitor_salvo = layout.get("monitor")
    monitor = next(
        (screen for screen in monitores if screen.name() == monitor_salvo),
        None,
    )
    if monitor is None:
        try:
            monitor = janela.screen()
        except (AttributeError, RuntimeError):
            monitor = None
    if monitor not in monitores:
        monitor = app.primaryScreen() if app is not None else None
    if monitor is None and monitores:
        monitor = monitores[0]

    if monitor is None:
        janela.setGeometry(*GEOMETRIA_APP)
        janela._hen_screen_detected = False
        janela._hen_monitor_name = ""
    else:
        janela.setGeometry(*geometria_monitor_responsiva(monitor))
        janela._hen_screen_detected = True
        janela._hen_monitor_name = monitor.name() or ""

    janela._hen_start_maximized = maximizada
    return maximizada


def exibir_janela_adaptativa(janela) -> bool:
    """Exibe a janela maximizada, exceto para estado normal explicitamente salvo."""
    maximizada = getattr(janela, "_hen_start_maximized", None)
    if maximizada is None:
        maximizada = preparar_janela_adaptativa(janela)
    if maximizada:
        janela.showMaximized()
    else:
        janela.showNormal()
    return bool(maximizada)


def tamanhos_splitter_para_janela(
    janela,
    splitter,
    fallback: Sequence[int],
    proporcoes: Sequence[float],
    *,
    horizontal: bool,
) -> list[int]:
    """Usa dimensões reais quando há monitor e constantes somente no fallback."""
    if not getattr(janela, "_hen_screen_detected", False):
        return [int(value) for value in fallback]
    dimensao = splitter.width() if horizontal else splitter.height()
    if dimensao <= 1:
        dimensao = janela.width() if horizontal else janela.height()
    tamanhos = tamanhos_splitter_proporcionais(dimensao, proporcoes)
    return tamanhos or [int(value) for value in fallback]
