# 📁 COMPARTILHADO_.TRADUZIR/tradutor_erros.py
#
# Ponto de entrada público do módulo de tradução.
# Os terminais importam daqui — este arquivo não muda nunca.
#
# USO:
#     from COMPARTILHADO_.TRADUZIR.tradutor_erros import traduzir
#     texto_pt = traduzir("NameError: name 'x' is not defined")

from _MOTORES_.TRADUTOR.tradutor_erros import (
    definir_traducao_ativa,
    traduzir,
    traducao_ativa,
)

__all__ = ["traduzir", "traducao_ativa", "definir_traducao_ativa"]
