# 📁 _MOTORES_.EDITORES/Utilidades/texto_utils.py
# Versão única — usada por _MOTORES_.EDITORES e _MOTORES_

def obter_indentacao(linha: str) -> int:
    """Retorna o número de espaços de indentação da linha."""

    return len(linha) - len(linha.lstrip())

def precisa_aumentar_indentacao(linha: str) -> bool:
    """Retorna True se a linha termina com ':', indicando que o próximo bloco deve ser indentado."""

    return linha.rstrip().endswith(':')
