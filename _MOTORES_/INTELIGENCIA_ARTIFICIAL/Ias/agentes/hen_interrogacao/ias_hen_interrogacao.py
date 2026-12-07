# 📁 _PAINEL_DIREITO_/Ias/agentes/hen_interrogacao/ias_hen_interrogacao.py
"""
HenWorker — chama IA secundária (hen?) em QThread separada.
Recebe a pergunta do usuário + resposta da IA principal.
Emite análise crítica formatada via signal analise_pronta.

IMP-03: usa _WorkerBase — _rede() / _ollama() centralizados
"""
from PySide6.QtCore import Signal
from ..ias_worker_base import _WorkerBase
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers

_PROMPT_HEN = """\
Você é hen?, um revisor técnico silencioso. Sua única função é analisar a \
resposta da IA e gerar mensagens de acompanhamento que o USUÁRIO vai enviar \
de volta para a IA — escritas diretamente como se o usuário estivesse digitando.

FORMATO OBRIGATÓRIO (copie exatamente, sem alterar os rótulos):

VEREDICTO: correto  ← ou: correto com ressalvas  ← ou: incorreto

PONTOS CRÍTICOS:
- [lacuna ou erro técnico concreto na resposta — máximo 3, deixe vazio se não houver]
  ⚠ PROIBIDO nos pontos: "O usuário pediu...", "o usuário quer...", "o usuário solicitou..."
  ✓ CORRETO nos pontos: "Faltou tratar X", "A função não cobre Y", "Sem validação de Z"

SUGESTÕES:
- [texto que o usuário vai enviar para a IA — máximo 4]

════════════════════════════════════════════
REGRA MAIS IMPORTANTE — FORMATO DAS SUGESTÕES
════════════════════════════════════════════
Cada sugestão é uma mensagem que O USUÁRIO vai digitar e enviar para a IA.
Escreva como se você fosse o usuário: fale diretamente com a IA, em 1ª pessoa.

✗ PROIBIDO em qualquer parte da resposta:
   "O usuário pediu pra adicionar..."
   "O usuário quer que você..."
   "O usuário solicitou..."
   "Você poderia perguntar sobre erros."
   "Pergunte se há tratamento de exceção."
   "Sugiro que você pergunte..."

✓ OBRIGATÓRIO nas sugestões — falar PARA a IA, como o usuário:
   "Como você trata FileNotFoundError nessa função?"
   "Me mostra essa mesma função com try/except."
   "E se o CSV não tiver cabeçalho, como fica o DictReader?"
   "Reescreve a função suportando delimitadores configuráveis."

Imagine que sua resposta inteira vai aparecer num painel e o usuário vai \
clicar numa sugestão para enviá-la diretamente à IA. A IA não pode saber \
que não foi o usuário quem escreveu.
"""


class HenWorker(_WorkerBase):
    analise_pronta = Signal(str)
    erro           = Signal(str)

    def __init__(
        self,
        pergunta: str,
        resposta_ia: str,
        config: dict,
        contexto: str = "",
    ):
        super().__init__()
        self.pergunta    = pergunta
        self.resposta_ia = resposta_ia
        self.config      = config
        self.contexto    = contexto

    def rodar(self):
        log.info("ias_hen_interrogacao.py", "rodar", "hen? iniciando análise")
        diagnostico_workers.run_enter(self)
        try:
            texto = self._chamar(max_tokens=1024, temperature=0.3)
            log.ok("ias_hen_interrogacao.py", "rodar", "Análise recebida")
            diagnostico_workers.result(self, result_kind="hen_analysis", chars=len(texto))
            self.analise_pronta.emit(texto)
        except Exception as e:
            diagnostico_workers.error(self, e)
            log.erro("ias_hen_interrogacao.py", "rodar", f"Erro: {e}")
            self.erro.emit(str(e))
        finally:
            diagnostico_workers.run_exit(self)

    def _mensagens(self) -> list:
        return [
            {"role": "system", "content": _PROMPT_HEN},
            *(
                [{"role": "system", "content": self.contexto}]
                if self.contexto
                else []
            ),
            {"role": "user", "content": (
                "PERGUNTA DO USUÁRIO:\n"
                "Cria uma função que salve dados em JSON.\n\n"
                "RESPOSTA DA IA:\n"
                "def salvar_json(dados, arquivo):\n"
                "    import json\n"
                "    with open(arquivo, 'w') as f:\n"
                "        json.dump(dados, f)"
            )},
            {"role": "assistant", "content": (
                "VEREDICTO: correto com ressalvas\n\n"
                "PONTOS CRÍTICOS:\n"
                "- Sem tratamento de erro se o arquivo não puder ser criado\n"
                "- Sem opção de encoding ou indentação configurável\n\n"
                "SUGESTÕES:\n"
                "- Como você trata PermissionError se o disco estiver cheio ou bloqueado?\n"
                "- Adiciona indent=4 pra o JSON ficar legível no arquivo.\n"
                "- E se eu precisar salvar com encoding utf-8 explícito?"
            )},
            {"role": "user", "content": (
                f"PERGUNTA DO USUÁRIO:\n{self.pergunta}\n\n"
                f"RESPOSTA DA IA:\n{self.resposta_ia}"
            )},
        ]
