# 📁 _PAINEL_DIREITO_/Ias/ias_planejador.py
"""
PlanejadorWorker — agente que analisa a pergunta e gera um plano de raciocínio
ANTES de a IA principal responder. Aumenta qualidade e estrutura das respostas.

IMP-03: usa _WorkerBase — _rede() / _ollama() centralizados
IMP-02: config já vem de provedor_para_papel("planejador") em painel_ia.py
"""
from PySide6.QtCore import Signal
from .ias_worker_base import _WorkerBase
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers

_PROMPT_PLANEJADOR = """\
Você é um Planejador de Raciocínio. Analisa a solicitação do usuário e produz \
um plano estruturado que a IA principal deve seguir ao responder.

Produza APENAS o plano — sem introduções, sem saudações, sem explicações extras.
Seja conciso: máximo 6 pontos no plano.

FORMATO OBRIGATÓRIO:
🎯 OBJETIVO: [o que exatamente o usuário quer, em 1 linha]
⚠️ CUIDADOS: [armadilhas, edge cases, o que NÃO fazer — ou "nenhum" se simples]
📋 PLANO:
1. [primeiro passo concreto]
2. [segundo passo]
...

Se a solicitação for simples (pergunta factual, conversa casual), use:
🎯 OBJETIVO: [objetivo]
⚠️ CUIDADOS: nenhum
📋 PLANO: Responder diretamente com precisão e exemplos se necessário.
"""


class PlanejadorWorker(_WorkerBase):
    plano_pronto = Signal(str)
    erro         = Signal(str)

    def __init__(self, pergunta: str, historico: list, config: dict):
        super().__init__()
        self.pergunta  = pergunta
        self.historico = historico
        self.config    = config

    def rodar(self):
        log.info("ias_planejador.py", "rodar", "Planejador iniciando análise")
        diagnostico_workers.run_enter(self)
        try:
            texto = self._chamar(max_tokens=512, temperature=0.2)
            log.ok("ias_planejador.py", "rodar", f"Plano recebido ({len(texto)} chars)")
            diagnostico_workers.result(self, result_kind="plan", chars=len(texto))
            self.plano_pronto.emit(texto)
        except Exception as e:
            diagnostico_workers.error(self, e)
            log.erro("ias_planejador.py", "rodar", f"Erro: {e}")
            self.erro.emit(str(e))
        finally:
            diagnostico_workers.run_exit(self)

    def _mensagens(self) -> list:
        msgs_recentes = [m for m in self.historico if m["role"] != "system"][-6:]
        ctx = [{"role": m["role"], "content": m["content"][:400]} for m in msgs_recentes]
        return [
            {"role": "system", "content": _PROMPT_PLANEJADOR},
            *ctx,
            {"role": "user", "content": f"Solicitação atual:\n{self.pergunta}"},
        ]
