# 📁 _PAINEL_DIREITO_/Ias/ias_critico.py
"""
CriticoWorker — revisa a resposta da IA principal antes de chegar ao usuário.
Se detectar erro grave, emite REVISAR + feedback → IA se auto-corrige (1 tentativa).

IMP-03: usa _WorkerBase — _rede() / _ollama() centralizados
IMP-02: config já vem de provedor_para_papel("critico") em painel_ia.py
"""
import re

from PySide6.QtCore import Signal
from .ias_worker_base import _WorkerBase
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers

_PROMPT_CRITICO = """\
Você é um Crítico técnico invisível. Analisa a resposta de uma IA e decide se ela \
precisa ser revisada ANTES de o usuário ver.

Solicite revisão APENAS para erros graves:
- Código com bugs evidentes (sintaxe errada, lógica incorreta, crash garantido)
- Resposta que não resolve o que foi pedido
- Informação factualmente errada e verificável

NÃO solicite revisão por:
- Estilo, formatação ou comprimento
- Falta de exemplos extras
- Respostas corretas mas incompletas
- Preferências subjetivas

FORMATO OBRIGATÓRIO (copie exatamente, sem texto adicional):

Se correto:
VEREDICTO: APROVADO

Se há erro grave:
VEREDICTO: REVISAR
PROBLEMA: [descrição do erro — máximo 2 linhas]
CORREÇÃO: [o que a IA deve fazer diferente — máximo 2 linhas]
"""


class CriticoWorker(_WorkerBase):
    critica_pronta = Signal(str)
    erro           = Signal(str)

    def __init__(self, pergunta: str, resposta_ia: str, config: dict):
        super().__init__()
        self.pergunta    = pergunta
        self.resposta_ia = resposta_ia
        self.config      = config

    def rodar(self):
        log.info("ias_critico.py", "rodar", "Crítico iniciando análise")
        diagnostico_workers.run_enter(self)
        try:
            if _resposta_tem_ferramenta(self.resposta_ia):
                log.ok(
                    "ias_critico.py",
                    "rodar",
                    "Blocos HEN-* detectados — revisão ignorada.",
                )
                self.critica_pronta.emit("VEREDICTO: APROVADO")
                return
            texto = self._chamar(max_tokens=256, temperature=0.1)
            log.ok("ias_critico.py", "rodar", f"Crítica: {texto[:80]}")
            diagnostico_workers.result(self, result_kind="critique", chars=len(texto))
            self.critica_pronta.emit(texto)
        except Exception as e:
            diagnostico_workers.error(self, e)
            log.erro("ias_critico.py", "rodar", f"Erro: {e}")
            self.erro.emit(str(e))
        finally:
            diagnostico_workers.run_exit(self)

    def _mensagens(self) -> list:
        return [
            {"role": "system", "content": _PROMPT_CRITICO},
            {"role": "user", "content": (
                f"PEDIDO DO USUÁRIO:\n{self.pergunta}\n\n"
                f"RESPOSTA DA IA:\n{self.resposta_ia[:3000]}"
            )},
        ]


def _resposta_tem_ferramenta(resposta: str) -> bool:
    return bool(
        re.search(
            r"\bHEN-(?:CRIAR|EDITAR|PATCH|DELETAR|DEL|LER|LISTAR|"
            r"EXEC|RUN|PWSH|GIT|PIP)\b",
            resposta,
            re.IGNORECASE,
        )
    )
