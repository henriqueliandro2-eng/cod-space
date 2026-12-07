"""Acrescenta uma tradução legível sem alterar a mensagem técnica original."""

from _MOTORES_.TRADUTOR import traduzir, traducao_ativa


def incluir_traducao_legivel(texto: str, contexto: str) -> str:
    original = str(texto)
    if not traducao_ativa():
        return original

    traduzido = traduzir(original, contexto=contexto)
    if not traduzido or traduzido == original:
        return original

    separador = "" if original.endswith(("\n", "\r")) else "\n"
    return f"{original}{separador}\nTradução legível:\n{traduzido}"


__all__ = ["incluir_traducao_legivel"]
