"""Compatibilidade: o motor antigo encaminha ao motor oficial."""

from _MOTORES_.TRADUTOR._motor import _traduzir_str, traduzir

__all__ = ["traduzir", "_traduzir_str"]
