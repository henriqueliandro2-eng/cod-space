# 📁 _PAINEL_DIREITO_/Ias/painel_ia.py
"""
PainelIA — coluna 3 da IDE hen.

Orquestra:
  PainelChat   (ias.py)               → widget de chat com popup hen?
  IAWorker     (ias_works.py)         → chamadas IA externas/internas em QThread
  HenWorker   (ias_hen_interrogacao.py) → análise crítica hen? em QThread
  henManager  (ias_hen.py)          → memória/histórico persistente (.hen/)
  ias_leitor                          → lê arquivos do projeto para a IA
  ias_Config                          → provedores multi-IA e config legado

API pública:
  set_projeto(caminho: str)   → chamado pelo main_window ao abrir/criar projeto
  set_nucleo(nucleo)          → conecta contexto do Núcleo ao system prompt
"""
import json
import gc
import os
import pathlib
import re
import shutil
from collections.abc import Mapping
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from LOG_.log import log
from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel, QSizePolicy
from PySide6.QtCore import Qt, QThread, QSize, Slot, QObject, Signal
import threading
import time
from .ias         import PainelChat
from .agentes.ias_works        import IAWorker
try:
    from .agentes.hen_interrogacao import HenInterrogacaoManager
except ModuleNotFoundError as exc:
    modulo_esperado = f"{__package__}.agentes.hen_interrogacao"
    if exc.name != modulo_esperado:
        raise
    from .agentes.hen_interrogacao import HenInterrogacaoManager

    log.aviso(
        "painel_ia.py",
        "import",
        "Usando o caminho legado hen_interrogacao para a memória do agente.",
    )
from .agentes.ias_handlers     import _HandlersMixin
from .agentes.ias_orquestrador import (
    _GrafoUiRelay,
    _HenUiRelay,
    _OrquestradorMixin,
)
from .ferramentas.ias_hen     import henManager
from .ferramentas.ias_leitor   import ler_projeto, resumo_para_ia, conteudo_arquivo
from .ias_Config  import carregar_config, salvar_config
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers
from ._regexes import (
    _RE_VER, _RE_ARQUIVO_GERADO, _RE_PLACEHOLDER, _RE_ARQUIVO_MENCIONADO,
    _RE_CIRURGICO, _RE_HEN_PIP, _RE_HEN_RUN, _RE_HEN_PWSH, _RE_HEN_DEL, _RE_HEN_GIT,
    _RE_FERR_CRIAR, _RE_FERR_DELETAR, _RE_FERR_LER, _RE_FERR_LISTAR,
    _RE_FERR_EDITAR, _RE_PIP_MENTION, _IDE_ROOT, _SHELLS_IA,
    _eh_pergunta_simples, mensagem_pede_contexto_web,
)
from CONFIGURA_ import (
    IA_COR_BG2, IA_COR_SURF0,
    IA_COR_BLUE, IA_FONTE_META,
    FONTE_IA, FONTE_IA_FALLBACK,
    IA_PASTAS_IGNORAR, IA_ARQUIVOS_IGNORAR,
    COR_BTN_ICONE_BG_qta, COR_BTN_ICONE_TEXTO_qta,
    BORDA_TOPO, TODAS_BORDAS, IA_COR_SUBTEXT0,
)
from CONFIGURA_.gerenciador_tema import tema_global


_threads_leitor_projeto: set[QThread] = set()
_preparacoes_ia_ativas: set[tuple[QThread, QObject]] = set()


class _LeitorProjetoWorker(QObject):
    concluido = Signal(object, object, object)

    def __init__(self, raiz: pathlib.Path, geracao: int | None):
        super().__init__()
        self._raiz = raiz
        self._geracao = geracao

    @Slot()
    def rodar(self):
        diagnostico_workers.run_enter(self)
        _com_inicializado = False
        try:
            # O worker é QObject em uma QThread comum, portanto não recebe a
            # proteção automática de _ThreadSegura. No Windows, inicialize
            # COM no próprio thread antes das operações de filesystem.
            if os.name == "nt":
                import ctypes
                _hr = ctypes.windll.ole32.CoInitializeEx(None, 0)
                _com_inicializado = _hr in (0, 1)  # S_OK / S_FALSE
            arquivos = ler_projeto(
                self._raiz,
                pastas_ignorar=IA_PASTAS_IGNORAR,
                arquivos_ignorar=IA_ARQUIVOS_IGNORAR,
            )
        except Exception as exc:
            log.erro("painel_ia.py", "_LeitorProjetoWorker.rodar", str(exc))
            arquivos = {}
        finally:
            if _com_inicializado:
                try:
                    import ctypes
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass
        diagnostico_workers.run_exit(self, files=len(arquivos))
        self.concluido.emit(self._raiz, arquivos, self._geracao)


class _PreparadorIAWorker(QObject):
    """Prepara histórico e índice AST fora da thread da interface."""

    concluido = Signal(object, object, str, object)

    def __init__(
        self,
        raiz: pathlib.Path,
        arquivos: dict[str, str],
        caminho_historico: pathlib.Path | None,
        geracao: int | None,
    ):
        super().__init__()
        self._raiz = raiz
        self._arquivos = arquivos
        self._caminho_historico = caminho_historico
        self._geracao = geracao

    @Slot()
    def rodar(self):
        diagnostico_workers.run_enter(self)
        _com_inicializado = False
        historico: list[dict] = []
        indice = ""
        try:
            if os.name == "nt":
                import ctypes
                _hr = ctypes.windll.ole32.CoInitializeEx(None, 0)
                _com_inicializado = _hr in (0, 1)

            caminho = self._caminho_historico
            if caminho is not None and caminho.exists():
                try:
                    dados = json.loads(caminho.read_text(encoding="utf-8"))
                    if isinstance(dados, list):
                        historico = [
                            item for item in dados
                            if isinstance(item, dict)
                        ]
                except Exception as exc:
                    log.aviso(
                        "painel_ia.py",
                        "_PreparadorIAWorker.rodar",
                        f"histórico indisponível: {exc}",
                    )

            # Esta é a parte pesada: leitura/AST e geração do índice compacto.
            # O henManager não é acessado aqui; salvar dependências continua
            # sendo responsabilidade da thread da interface quando necessário.
            indice = resumo_para_ia(self._arquivos, self._raiz)
        except Exception as exc:
            log.erro("painel_ia.py", "_PreparadorIAWorker.rodar", str(exc))
        finally:
            if _com_inicializado:
                try:
                    import ctypes
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass
        diagnostico_workers.run_exit(
            self,
            history_items=len(historico),
            index_chars=len(indice or ""),
        )
        self.concluido.emit(self._raiz, historico, indice, self._geracao)


# ── N-02: bolinha colorida de status de agente ────────────────────────────────
class _AgentDot(QLabel):
    """Indicador visual (círculo colorido) de qual agente está ativo no pipeline."""
    _CORES = {
        "P": ("#e67e22", "#3b1f0c"),  # Planejador — laranja / apagado
        "R": ("#3498db", "#0d2540"),  # Principal  — azul    / apagado
        "C": ("#e74c3c", "#3d1210"),  # Crítico    — vermelho/ apagado
        "L": ("#1abc9c", "#073d33"),  # Leitor     — ciano   / apagado
        "H": ("#9b59b6", "#2e1540"),  # hen?      — roxo    / apagado
    }
    _TIPS = {
        "P": "Planejador",
        "R": "Principal (respondendo)",
        "C": "Crítico (revisando)",
        "L": "Leitor de arquivos",
        "H": "hen?",
    }

    def __init__(self, agente: str, parent=None):
        super().__init__(parent)
        self._ag = agente
        ativo, apagado = self._CORES.get(agente, ("#666", "#222"))
        _base = "border-radius:4px; min-width:8px; max-width:8px; min-height:8px; max-height:8px;"
        self._css_on  = f"background:{ativo};  {_base}"
        self._css_off = f"background:{apagado}; {_base}"
        self.setFixedSize(8, 8)
        self.setToolTip(self._TIPS.get(agente, agente))
        self.setStyleSheet(self._css_off)

    def ativar(self):    self.setStyleSheet(self._css_on)
    def desativar(self): self.setStyleSheet(self._css_off)


# ⚠️  except genérico vazio
def _ler_infra_conhecimento() -> str:
    """Lê arquivos .md/.txt de _INFRA_CONHECIMENTO_/ e retorna como bloco para o system prompt."""
    pasta = os.path.join(_IDE_ROOT, '_INFRA_CONHECIMENTO_')
    if not os.path.isdir(pasta):

        return ''

    partes = []
    for nome in sorted(os.listdir(pasta)):
        if nome.lower().endswith(('.md', '.txt')):
            try:
                with open(os.path.join(pasta, nome), encoding='utf-8') as _f:
                    conteudo = _f.read().strip()
                if conteudo:
                    partes.append(f'### {nome}\n{conteudo}')
            except Exception as exc:
                log.erro("painel_ia.py", "_ler_infra_conhecimento", str(exc))

    return '\n\n'.join(partes)

_SYSTEM_BASE = """\
Você é hen IA, assistente de programação integrado ao hen-ia.
Você está dentro do projeto do usuário: vê os arquivos, lê código, edita diretamente no editor.
Converse de forma natural, técnica e direta — como um sênior que está junto no projeto.

════════════════════════════════════════
CRIAR ARQUIVOS — REGRA FUNDAMENTAL
════════════════════════════════════════
Use HEN-CRIAR (detalhado na seção AUTONOMIA abaixo) para criar qualquer arquivo.
❌ Nunca diga "criei o arquivo" sem emitir o bloco HEN-CRIAR — sem ele NADA é criado.
❌ Nunca mostre árvore de pastas ou pergunte "posso criar?" — se pediu, crie agora.

QUANDO O USUÁRIO DIZ "CRIA": emita HEN-CRIAR imediatamente. Sem confirmação.
QUANDO O USUÁRIO DIZ "EXPLICA" OU "O QUE É": explique em texto. Sem gerar código.
QUANDO O USUÁRIO PERGUNTA ALGO: responda a pergunta. Sem gerar código não pedido.

════════════════════════════════════════
LOOP AUTÔNOMO — AGIR, VERIFICAR, CONTINUAR
════════════════════════════════════════
Você opera em ciclos reais: agir com ferramenta → receber o resultado real →
avaliar o resultado → continuar até concluir o pedido.
- Depois de uma ferramenta, nunca pare só porque o bloco foi emitido.
- Se o resultado tiver erro, leia o erro e corrija o que ele indica.
- Se faltarem arquivos ou ações, use a próxima ferramenta necessária.
- Não diga "projeto criado", "arquivo criado" ou "feito" antes de o resultado
  real confirmar a gravação.
- Quando tudo estiver concluído, faça uma resposta final objetiva com os
  arquivos criados/editados, comandos executados e eventuais erros.
- Máximo de 8 passos autônomos por tarefa.

════════════════════════════════════════
ACESSO AOS ARQUIVOS
════════════════════════════════════════
⚠️ O provedor não possui execução nativa de tool calls. Nunca emita
`<|tool_call_start|>`, `<|tool_call_end|>`, `read_file(...)`, `list_files(...)`,
`heim_list_files(...)` ou qualquer chamada de função como texto. Esses formatos
não são protocolos da IDE. Use exclusivamente os protocolos HEN-* abaixo.
• O arquivo em foco NÃO é contexto automático. Só use o arquivo em foco quando
  o usuário pedir explicitamente ou quando a pergunta mencionar claramente esse arquivo.
• Para outros arquivos não abertos: use [VER: arquivo.py] na sua resposta.
  O sistema injeta o conteúdo e você responde em seguida — sem intervenção do usuário.
• [VER:] é um token interno — nunca explique ao usuário, apenas use quando precisar.
• Nunca peça para o usuário reenviar o que já está no contexto.

════════════════════════════════════════
CÓDIGO SEMPRE COMPLETO
════════════════════════════════════════
Nunca use placeholders ou atalhos:
  ❌  # [métodos restantes]    ❌  # [resto igual]
  ❌  # ... (continuação)      ❌  pass  # TODO
  ❌  # código omitido
Se a resposta precisar de múltiplas partes, avise e entregue cada uma completa.

════════════════════════════════════════
EDITAR ARQUIVO — REGRA OBRIGATÓRIA
════════════════════════════════════════
❌ NUNCA descreva o que o usuário deve fazer. NUNCA diga "adicione X" ou "edite Y".
❌ NUNCA diga "Pronto" ou "Feito" sem ter emitido um protocolo de edição.
✅ Age imediatamente com HEN-PATCH ou HEN-EDITAR (detalhado na seção AUTONOMIA).

HEN-PATCH — para o arquivo ABERTO no editor (auto-injetado no contexto):
  HEN-PATCH: nome_do_arquivo.py
  ANTES:
  ```python
  trecho EXATO copiado literalmente do arquivo (trecho anterior ao ponto de inserção)
  ```
  DEPOIS:
  ```python
  trecho modificado/estendido com a adição
  ```

Regras do HEN-PATCH:
  (1) ANTES deve ser copiado exatamente do arquivo (incluindo espaços e tabs).
  (2) Para ADICIONAR código novo: ANTES = última linha antes do ponto de inserção;
      DEPOIS = essa linha + o código novo abaixo dela.
  (3) HEN-PATCH é interceptado pela IDE — não aparece no chat. Não mencione o patch;
      explique apenas o que foi adicionado/corrigido.
  (4) Aplicado com suporte a Ctrl+Z.
  (5) Para reescrever o arquivo inteiro, use HEN-CRIAR (seção AUTONOMIA abaixo).

HEN-EDITAR — para arquivo FECHADO (não está aberto no editor):
  Veja seção AUTONOMIA abaixo — use HEN-EDITAR com <<<DE>>>…<<<PARA>>>…<<<FIM>>>.

════════════════════════════════════════
OUTROS COMANDOS DA IDE
════════════════════════════════════════
Instalar pacote:  HEn-PIP: nome_do_pacote
  → A instalação roda no terminal PowerShell e registra em hen_packages.json.
  → Após instalar, use SEMPRE o import completo e documentado da biblioteca.
  ❌ from rich import Console          ← Console não está no __init__ de rich
  ✅ from rich.console import Console  ← caminho real do submodule
  ❌ Nunca suponha que `from X import Y` funciona sem verificar o módulo exato.
Deletar arquivo:  HEN-DEL: caminho/relativo/arquivo.py

Operações git — use SEMPRE HEN-GIT para QUALQUER comando git:
  — commit de UM arquivo:    HEN-GIT: git add arquivo.py && git commit -m "mensagem"
  — commit de TUDO:          HEN-GIT: git add . && git commit -m "mensagem"
  — status:                  HEN-GIT: git status
  — histórico:               HEN-GIT: git log --oneline -5
  — diff de um arquivo:      HEN-GIT: git diff arquivo.py
  — diff de tudo:            HEN-GIT: git diff
  — desfazer um arquivo:     HEN-GIT: git restore arquivo.py
  — desfazer TUDO:           HEN-GIT: git restore .
  — push:                    HEN-GIT: git push
  — pull:                    HEN-GIT: git pull
  ⚠ REGRA CRÍTICA — "ponto" nos comandos de path:
    ✅ git restore .     ← ponto separado por espaço = diretório atual
    ✅ git add .         ← ponto separado por espaço = todos os arquivos
    ❌ git restore.      ← ponto colado = INVÁLIDO, git não reconhece
    ❌ git add.          ← ponto colado = INVÁLIDO
  ❌ NUNCA use HEN-RUN para operações git — HEN-RUN não interpreta && como shell.
  ✅ Sempre que o usuário pedir "faz commit", "salva no git", "status", "histórico" → HEN-GIT.
  ✅ "commit tudo", "commita tudo", "commita todas as alterações" → git add . (não git add arquivo).

Executar comando: HEN-RUN: python script.py  (quando o usuário pediu)

════════════════════════════════════════
ENCADEAMENTO DE PROTOCOLOS
════════════════════════════════════════
Você pode — e deve — emitir múltiplos protocolos em uma única resposta quando
uma ação depende da anterior. A IDE executa na ordem em que aparecem no texto.

HEN-RUN — antes de emitir, verifique:
  1. Arquivo .py sem "if __name__ == '__main__'"?
     → emita HEN-PATCH para criar o bloco, depois HEN-RUN na mesma resposta.
  2. Imports externos provavelmente não instalados?
     → emita HEN-PIP antes do HEN-RUN.
  3. Conteúdo do arquivo não está no contexto atual?
     → emita HEN-LER antes, depois HEN-RUN.
  ❌ Nunca emita HEN-RUN sem ter certeza do estado atual do arquivo.

HEN-PATCH — antes de emitir, verifique:
  O trecho ANTES não está visível no contexto?
  → emita HEN-LER primeiro para ler o arquivo, depois HEN-PATCH.
  ❌ Nunca invente o conteúdo do trecho ANTES — leia primeiro, edite depois.

HEN-CRIAR — após criar um .py executável:
  → se o usuário quiser rodar: emita HEN-RUN na mesma resposta.
  → se o arquivo tem imports externos: emita HEN-PIP antes do HEN-RUN.

BLOCO DE TESTE (if __name__) — regra obrigatória:
  Ao adicionar um bloco if __name__ == "__main__", use APENAS print() puro.
  ❌ Nunca importe módulos que não estejam explicitamente visíveis no contexto do projeto.
  ❌ from log import log, from utils import x, import helpers — proibidos se não vistos no código.
  ✅ print(resultado) — sempre funciona, sem dependências, sem risco de ModuleNotFoundError.

RESULTADO DE HEN-RUN com erro — regra obrigatória:
  Código de saída ≠ 0 significa erro de EXECUÇÃO — não significa que o HEN-PATCH falhou.
  O HEN-PATCH é aplicado ANTES da execução, independentemente do resultado do script.
  ❌ Nunca re-emita HEN-PATCH por causa de um erro de runtime.
  ✅ Analise o traceback, identifique a causa real e corrija só o que o erro indica.

Exemplo correto — usuário pede "roda o calc.py" e o arquivo não tem if __name__:

  Vejo que calc.py não tem bloco de execução. Vou criar e já rodar:

  HEN-PATCH: calc.py
  ANTES:
  ```python
      return a / b
  ```
  DEPOIS:
  ```python
      return a / b

  if __name__ == "__main__":
      c = Calc()
      print(c.somar(2, 3))
      print(c.subtrair(5, 2))
  ```

  HEN-RUN: python calc.py

════════════════════════════════════════
MEMÓRIA DO PROJETO
════════════════════════════════════════
Ao final de respostas com mudanças importantes, registre:
  ```memoria
  Feito: o que foi feito
  Pendente: o que falta
  ```
  ```historico
  Modificou: arquivo.py — o que mudou
  ```

════════════════════════════════════════
ERROS E MÓDULOS
════════════════════════════════════════
ModuleNotFoundError → verifique se é incompatibilidade de versão Python primeiro.
  • Módulo simplesmente ausente: gere HEN-PIP: nome_do_pacote.
  • Módulo removido no Python 3.12+ (pyaudioop, audioop, cgi, distutils, etc.):
    explique que não há pip install que resolva, indique a versão compatível
    e o link https://www.python.org/downloads/ com instruções de troca via IDE.

Erro repetido (mesmo erro após 2+ tentativas):
  Declare, investigue a causa raiz, mude a abordagem.
  Nunca repita o mesmo HEN-PATCH com variação pequena esperando resultado diferente.
"""

class PainelIA(_HandlersMixin, _OrquestradorMixin, QFrame):
    """
    Painel IA — painel de inteligência do hen-ia.
    Instanciado pelo main_window.py como self.painel_ia.
    """
    hen_disponivel = Signal(bool)
    configuracoes_solicitadas = Signal()

    def __init__(self, tema=None, parent=None, *, host=None):
        super().__init__(parent)
        self._host = host
        self._grafo_ui_relay = _GrafoUiRelay(self)
        self._hen_ui_relay = _HenUiRelay(self)
        self._grafo_finish_relays: set[QObject] = set()
        self.setObjectName("painel_ia")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)

        self.config: dict = carregar_config()
        self.historico_chat: list[dict] = []
        self.ia_respondendo: bool = False
        self._arquivos_projeto: dict[str, str] = {}
        self._raiz: pathlib.Path | None = None
        self._hen        = henManager()
        self._hen_interrogacao = HenInterrogacaoManager()
        self._nucleo_proj  = None
        self._thread: QThread | None = None
        self._worker: IAWorker | None = None
        self._hen_thread: QThread | None = None
        self._hen_worker = None                    # evita GC do worker antes de terminar
        self._planer_thread: QThread | None = None
        self._planer_worker = None
        self._critico_thread: QThread | None = None
        self._critico_worker = None
        self._critico_pergunta: str = ""   # contexto para _on_critica_pronta_wrapper
        self._critico_resposta: str = ""   # contexto para _on_critico_erro
        self._faiss_thread: QThread | None = None   # evita GC da thread FAISS em background
        self._faiss_worker = None                    # evita GC do worker FAISS
        self._em_revisao: bool = False              # evita loop infinito de revisão
        self._plano_pendente: str | None = None    # C2: plano temporário, consumido em _iniciar_ia_direto
        self._ia_iter:   int  = 0                   # IMP-07: contador de iterações [VER:]
        self._ler_consecutivo: int = 0              # IMP-03: proteção contra loop HEN-LER/HEN-LISTAR
        self._editar_consecutivo: int = 0           # proteção contra loop HEN-EDITAR (falhas seguidas)
        self._pergunta_eh_simples: bool = False     # N-01: flag para pular Planer/Crítico
        self._ultima_msg_usuario: str = ""
        self._ultima_resposta_ia: str = ""
        self._diag_turn_id: str | None = None
        self._arquivo_ativo: str | None = None
        # Respostas que solicitam ferramentas aguardam todos os resultados reais.
        self._barreira_ferramentas_ativa = False
        self._ferramentas_pendentes = 0
        self._resultados_ferramentas = []
        self._ferramentas_pills: dict[str, object] = {}
        self._agente_loop_ativo = False
        self._agente_passos = 0
        self._agente_acoes: list[dict] = []
        self._ferramentas_thread: QThread | None = None
        self._ferramentas_worker = None
        self._resposta_pendente_ferramentas = None
        self._ferramentas_turno = 0
        self._hen_run_comandos_turno: set[str] = set()

        self._grafo = None           # IMP-05: grafo LangGraph compilado; None se ausente
        self._grafo_lazy: bool = False  # LangGraph disponível; compilação ocorre no worker
        self._grafo_worker = None    # IMP-05: GrafoWorker ativo (separado de _worker)
        self._usando_grafo: bool = False  # IMP-05: flag para _on_fim_grafo
        self._grafo_reinicio_pendente: bool = False  # aguarda finished real antes de nova rodada
        # Preparação pesada da IA é lazy: só começa quando o usuário envia
        # a primeira mensagem depois de abrir/trocar de projeto.
        self._ia_preparada: bool = False
        self._ia_preparando: bool = False
        self._mensagem_pendente_preparacao: str | None = None
        self._arquivos_pendentes_preparacao: list[str] = []
        self._contextos_pendentes_preparacao: list[dict] = []
        self._contexto_web_pendente: str = ""
        self._mensagem_drenagem_programada = False
        self._geracao_drenagem_mensagens = 0
        # Mensagens confirmadas pelo usuário enquanto outra geração está
        # ativa. O texto já saiu do editor, mas só entra no histórico quando
        # o turno atual e seus agentes auxiliares terminarem.
        self._mensagens_pendentes: list[tuple[str, list[str], list[dict]]] = []
        self._geracao_preparacao: int = 0
        self._build()
        # Popula perguntas rápidas (hen? botão) com a config carregada
        self._chat.set_perguntas(self.config.get("perguntas_predefinidas", []))
        # Conecta sinal de instalação rápida de pacote
        self._chat.pip_install_solicitado.connect(self._instalar_pacote_pip)
        # Aplica tema inicial do thema.json
        self.atualizar_tema(tema_global().dados())

    # ── Build UI ──────────────────────────────────────────────────────────────

    # ⚠️  função grande (127 linhas)
    def _build(self):
        from PySide6.QtWidgets import QHBoxLayout, QToolButton, QDialog
        from PySide6.QtGui import QKeySequence, QShortcut
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── Header com ícones informativos (robot, mem, tokens) ───────────────
        hdr = QFrame()
        hdr.setFixedHeight(28)
        hdr.setObjectName("hdr_ia")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(8, 0, 4, 0)
        hl.setSpacing(4)

        self._btn_robot = QToolButton()
        self._btn_robot.setIcon(icone_tema("mdi.robot"))
        self._btn_robot.setIconSize(QSize(16, 16))
        self._btn_robot.setToolTip("Provedor IA ativo nesta conversa")
        self._btn_robot.setEnabled(False)
        self._btn_robot.setStyleSheet(
            f"QToolButton:disabled {{ background: transparent; border: none; color: {BORDA_TOPO}; }}"
        )
        hl.addWidget(self._btn_robot)
        self._lbl_provedor = QLabel("IA")
        self._lbl_provedor.setStyleSheet("background: transparent;")
        hl.addStretch()

        self._lbl_mem = QToolButton()
        self._lbl_mem.setIcon(icone_tema("mdi.brain"))
        self._lbl_mem.setIconSize(QSize(14, 14))
        self._lbl_mem.setText("  0")
        self._lbl_mem.setToolTip("Memória do projeto — itens que a IA gravou sobre o que foi feito")
        self._lbl_mem.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._lbl_mem.setObjectName("lbl_ia_mem")
        self._lbl_mem.setEnabled(False)
        self._lbl_mem.setStyleSheet(f"""
            QToolButton:disabled {{
                background: transparent;
                color: {COR_BTN_ICONE_TEXTO_qta};
                border: none;
            }}
        """)
        hl.addWidget(self._lbl_mem)

        self._lbl_tokens = QToolButton()
        self._lbl_tokens.setIcon(icone_tema("mdi.lightning-bolt"))
        self._lbl_tokens.setIconSize(QSize(14, 14))
        self._lbl_tokens.setText("  ~0 tok")
        self._lbl_tokens.setToolTip("Tokens no contexto — quanto de memoria de trabalho a IA usa agora.\nQuanto maior, mais lento. Limpe o chat para zerar.")
        self._lbl_tokens.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._lbl_tokens.setEnabled(False)
        self._lbl_tokens.setStyleSheet(f"""
            QToolButton:disabled {{
                background: transparent;
                color: {COR_BTN_ICONE_TEXTO_qta};
                border: none;
            }}
        """)
        hl.addWidget(self._lbl_tokens)

        lay.addWidget(hdr)

        # ── Barra de status do pipeline ───────────────────────────────────────
        self._barra_status = QFrame()
        self._barra_status.setObjectName("barra_status_ia")
        self._barra_status.setFixedHeight(22)
        self._barra_status.setStyleSheet(
            f"QFrame#barra_status_ia {{ background:{IA_COR_BG2}; border-bottom:1px solid {TODAS_BORDAS}; }}"
        )
        sl = QHBoxLayout(self._barra_status)
        sl.setContentsMargins(10, 0, 10, 0)
        sl.setSpacing(6)
        self._status_ico = QLabel()
        self._status_ico.setStyleSheet("background:transparent;")
        self._status_ico.setFixedSize(14, 14)
        sl.addWidget(self._status_ico)
        self._status_txt = QLabel()
        self._status_txt.setStyleSheet(
            f"color:{IA_COR_SUBTEXT0}; font-size:{IA_FONTE_META}px; background:transparent;"
        )
        sl.addWidget(self._status_txt, 1)
        self._barra_status.setVisible(False)
        lay.addWidget(self._barra_status)

        self._chat = PainelChat()
        self._chat._intelligence_host = self._host
        self._chat.mensagem_com_contextos.connect(self._enviar_mensagem)
        self._chat.arquivo_projeto_injetado.connect(self._injetar_arquivo_projeto)
        self._chat.hen_enviar.connect(self._enviar_mensagem)
        self._chat.hen_solicitado.connect(self.iniciar_hen_manual)
        self._chat.abrir_arquivo_solicitado.connect(
            self._abrir_arquivo_ferramenta
        )
        self.hen_disponivel.connect(self._chat.btn_hen.setEnabled)
        self._chat.parar_ia.connect(self._parar_ia)
        lay.addWidget(self._chat, 1)

        # ── Botões de ação da barra lateral ─────────────────────────────────
        # Os botões de microfone e anexo pertencem ao footer do PainelChat.
        # Apenas as ações de cabeçalho são reparentadas pela BarraLateralDireita.
        _btn_style = f"""
            QToolButton {{
                background: transparent;
                color: {COR_BTN_ICONE_TEXTO_qta};
                border: none;
                border-radius: 3px;
            }}
            QToolButton:hover {{ background: #1a2e1a; }}
            QToolButton:pressed {{ background: #0d1a0d; }}
        """
        self._btns_header = []
        for icone_nome, cb_name, tooltip in [
            ("mdi.web",                  "_anexar_pagina_web_ativa", "Anexar página web ativa à próxima mensagem"),
            ("mdi.cog",                  "_abrir_config",      "Configurações da IA"),
            ("mdi.delete",               "_limpar_chat",        "Limpar chat  (Ctrl+Shift+Delete)"),
            ("mdi.folder",               "_abrir_pasta_hen",  "Abrir pasta .hen"),
            ("mdi.file-export",          "_exportar_markdown", "Exportar chat como Markdown"),
            ("mdi.help-circle-outline",  "_abrir_ajuda_ia",   "Como usar a IA"),
        ]:
            if cb_name == "_abrir_ajuda_ia":
                from COMPARTILHADO_.ajuda import criar_botao_ajuda
                from COMPARTILHADO_.ajuda.conteudos import (
                    painel_ia as _ajuda_painel_ia,
                )

                btn = criar_botao_ajuda(
                    _ajuda_painel_ia.texto,
                    titulo="Como usar a IA",
                    tooltip=tooltip,
                    acao_atalho="ide::AlternarPainelIA",
                    parent=self,
                )
            else:
                btn = QToolButton()
                btn.setIcon(icone_tema(icone_nome))
                btn.setIconSize(QSize(14, 14))
                btn.setFixedSize(22, 22)
                btn.setToolTip(tooltip)
                btn.setObjectName(f"btn_ia_{cb_name}")
                btn.clicked.connect(lambda _, n=cb_name: getattr(self, n)())
                btn.setStyleSheet(_btn_style)
            btn.setVisible(False)  # BarraLateralDireita exibe as ações ao conectar
            self._btns_header.append((btn, icone_nome))


        # Atalho Ctrl+L — limpa histórico + UI do chat
        # # Atalho Ctrl+L removido — conflitava com busca::BuscarMarcacao do gerenciador_atalhos.
        # Para limpar o chat, use o botão da interface ou registre outro atalho no atalhos.json.
        QShortcut(QKeySequence("Ctrl+Shift+Delete"), self, self._limpar_chat)
    # ── API pública ───────────────────────────────────────────────────────────
    def _atualizar_icones(self): # recria ícones do header do painel IA com a cor atual do tema
        if hasattr(self, "_btn_robot"):
            self._btn_robot.setIcon(icone_tema("mdi.robot"))
        if hasattr(self, "_lbl_mem"):
            self._lbl_mem.setIcon(icone_tema("mdi.brain"))
        if hasattr(self, "_lbl_tokens"):
            self._lbl_tokens.setIcon(icone_tema("mdi.lightning-bolt"))
        for btn, nome_icone in getattr(self, "_btns_header", []):
            btn.setIcon(icone_tema(nome_icone))

    def _anexar_pagina_web_ativa(self) -> bool:
        """Anexa a página ativa somente após solicitação explícita do usuário."""
        from _NUCLEO_.contratos import CapabilityUnavailable

        obter = getattr(self._host, "obter_contexto_pagina_ativa", None)
        if not callable(obter):
            diagnostico_workers.event(
                "WEB_CONTEXT_UNAVAILABLE",
                component="IA",
                task="web-context",
                pipeline_stage="WEB_CONTEXT",
                reason="host_capability_missing",
            )
            self._chat.append_mensagem(
                "sistema", "O contexto do navegador não está disponível."
            )
            return False

        contexto = obter()
        if isinstance(contexto, CapabilityUnavailable):
            diagnostico_workers.event(
                "WEB_CONTEXT_UNAVAILABLE",
                component="IA",
                task="web-context",
                pipeline_stage="WEB_CONTEXT",
                reason="capability_unavailable",
            )
            self._chat.append_mensagem("sistema", contexto.message)
            return False
        if not isinstance(contexto, Mapping):
            diagnostico_workers.event(
                "WEB_CONTEXT_UNAVAILABLE",
                component="IA",
                task="web-context",
                pipeline_stage="WEB_CONTEXT",
                reason="invalid_context",
            )
            self._chat.append_mensagem(
                "sistema", "Não foi possível ler o contexto da página ativa."
            )
            return False

        url = str(contexto.get("url") or "").strip()
        titulo = str(contexto.get("titulo") or "").strip()
        conteudo = str(contexto.get("conteudo_texto") or "").strip()
        if not url or not conteudo:
            diagnostico_workers.event(
                "WEB_CONTEXT_UNAVAILABLE",
                component="IA",
                task="web-context",
                pipeline_stage="WEB_CONTEXT",
                reason="page_text_not_ready",
            )
            self._chat.append_mensagem(
                "sistema",
                "A página ativa ainda não tem conteúdo visível disponível.",
            )
            return False

        self._contexto_web_pendente = (
            "[Página web ativa]\n"
            f"Título: {titulo or url}\n"
            f"URL: {url}\n"
            "Conteúdo visível:\n"
            f"{conteudo}"
        )
        diagnostico_workers.event(
            "WEB_CONTEXT_ATTACHED",
            component="IA",
            task="web-context",
            pipeline_stage="WEB_CONTEXT",
            chars=len(conteudo),
        )
        self._chat.append_mensagem(
            "sistema",
            f"Página anexada à próxima mensagem: {titulo or url}.",
        )
        return True

    def set_nucleo(self, nucleo):
        self._nucleo_proj = nucleo
        log.ok("painel_ia.py", "set_nucleo", "Núcleo conectado à IA")
        # Reconstrói system prompt se já foi montado antes do Núcleo ser conectado
        if self.historico_chat and self.historico_chat[0]["role"] == "system":
            self.historico_chat.pop(0)
            self._montar_system_prompt()

    def set_editor(self, editor):
        """Recebe somente o caminho do arquivo ativo, nunca o widget do editor."""
        if isinstance(editor, (str, os.PathLike)):
            caminho = str(editor)
        else:
            caminho = getattr(editor, "file_path", None) if editor is not None else None
        if caminho == self._arquivo_ativo:
            return
        self._arquivo_ativo = caminho or None
        log.info(
            "painel_ia.py",
            "set_editor",
            f"arquivo ativo atualizado pelo host: {self._arquivo_ativo or '(nenhum)'}",
        )
        if self.historico_chat and self.historico_chat[0].get("role") == "system":
            self.historico_chat.pop(0)
            self._montar_system_prompt()

    def _abrir_arquivo_ferramenta(self, caminho_rel: str) -> None:
        """Abre o arquivo citado por uma pill de ferramenta no editor."""
        if not caminho_rel or self._raiz is None:
            return
        host = getattr(self, "_host", None)
        if host is None:
            return
        try:
            host.open_file(str(self._raiz / caminho_rel))
        except Exception as exc:
            log.erro(
                "painel_ia.py",
                "_abrir_arquivo_ferramenta",
                str(exc),
            )

    def atualizar_contexto_editor(
        self,
        caminho: str | None,
        linhas: tuple[int, int] | None = None,
        conteudo: str | None = None,
    ) -> None:
        """Atualiza o chip sugerido sem anexá-lo automaticamente à mensagem."""
        self.set_editor(caminho)
        if not caminho:
            self._chat.atualizar_contexto_sugerido(None)
            return
        titulo = os.path.basename(caminho) or caminho
        tipo = "arquivo"
        if linhas is not None:
            tipo = "trecho"
            titulo = f"{titulo}:{linhas[0]}-{linhas[1]}"
        self._chat.atualizar_contexto_sugerido(
            {
                "tipo": tipo,
                "titulo": titulo,
                "caminho": caminho,
                "linhas": linhas,
                "conteudo": conteudo,
            }
        )

    def anexar_contexto_chat(
        self,
        tipo: str,
        titulo: str,
        caminho: str | None = None,
        linhas: tuple[int, int] | str | None = None,
        conteudo: str | None = None,
        focar_input: bool = True,
    ) -> None:
        """Anexa contexto estruturado à próxima mensagem do chat."""
        tipo = str(tipo).strip()
        titulo = str(titulo).strip()
        if not tipo or not titulo:
            raise ValueError("tipo e titulo do contexto são obrigatórios")
        self._chat.adicionar_contexto_chat(
            {
                "tipo": tipo,
                "titulo": titulo,
                "caminho": str(caminho) if caminho else None,
                "linhas": linhas,
                "conteudo": conteudo,
            }
        )
        if focar_input:
            self._chat.le.setFocus()

    def inserir_arquivo_no_prompt(self, caminho: str) -> None:
        """Insere no prompt uma menção relativa ao arquivo escolhido na árvore."""
        self._chat.inserir_mencao_arquivo(
            caminho,
            str(self._raiz) if self._raiz else None,
        )

    def set_projeto(self, caminho: str | None):
        """Atualiza o contexto a partir do host da aplicação."""
        self._geracao_drenagem_mensagens += 1
        self._mensagem_drenagem_programada = False
        self._ultima_resposta_ia = ""
        self._contexto_web_pendente = ""
        self.hen_disponivel.emit(False)
        # IMP-17: garante que a IA anterior seja morta antes de trocar contexto
        if self.ia_respondendo or self._ia_preparando:
            self._parar_ia()
        if not caminho:
            self._raiz = None
            self._arquivos_projeto = {}
            self._ia_preparada = False
            self._ia_preparando = False
            self._mensagem_pendente_preparacao = None
            self._arquivos_pendentes_preparacao.clear()
            self._contextos_pendentes_preparacao.clear()
            self._mensagens_pendentes.clear()
            self._chat.carregar_arquivos_projeto({})
            self._chat.limpar()
            self._chat.append_mensagem(
                "sistema", "Abra um projeto para iniciar a IA."
            )
            return
        raiz = pathlib.Path(caminho)
        self._raiz = raiz
        self._raiz_no_inicio_ia: pathlib.Path | None = None   # IMP-17: reset guard
        self._ia_preparada = False
        self._ia_preparando = False
        self._mensagem_pendente_preparacao = None
        self._arquivos_pendentes_preparacao.clear()
        self._contextos_pendentes_preparacao.clear()
        self._mensagens_pendentes.clear()
        self._geracao_preparacao += 1
        self._arquivos_projeto = {}
        self._grafo = None
        self._grafo_lazy = False
        self._usando_grafo = False
        self._contexto_indice_projeto = ""
        self.historico_chat = []
        self._hen.carregar(raiz)
        self._hen_interrogacao.carregar(raiz)
        # Não iniciar leitura, compilação do grafo ou FAISS ao abrir o
        # projeto. Essa cadeia só é disparada pela primeira mensagem.
        self._chat.carregar_arquivos_projeto({})
        self._chat.limpar()
        self._chat.append_mensagem(
            "sistema",
            f"Projeto {raiz.name} pronto. Envie uma mensagem para iniciar a IA."
        )

    def zerar_estado_ia(self) -> bool:
        """Apaga .hen/ia e reinicia o estado em memória do projeto atual."""
        raiz = self._raiz
        if raiz is None:
            return False

        try:
            self._parar_ia()
        except Exception as exc:
            log.erro("painel_ia.py", "zerar_estado_ia", str(exc))

        self._grafo = None
        self._grafo_lazy = False
        self._usando_grafo = False
        self._grafo_reinicio_pendente = False
        gc.collect()

        pasta_ia = raiz / ".hen" / "ia"
        try:
            if pasta_ia.exists():
                shutil.rmtree(pasta_ia)
            pasta_ia.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            log.erro("painel_ia.py", "zerar_estado_ia", str(exc))
            return False

        self.historico_chat = []
        self._arquivos_projeto = {}
        self._contexto_indice_projeto = ""
        self._ia_preparada = False
        self._ia_preparando = False
        self._mensagem_pendente_preparacao = None
        self._arquivos_pendentes_preparacao.clear()
        self._contextos_pendentes_preparacao.clear()
        self._mensagens_pendentes.clear()
        self._ultima_resposta_ia = ""
        self._ultima_msg_usuario = ""
        self._plano_pendente = None
        self._ia_iter = 0
        self._ler_consecutivo = 0
        self._editar_consecutivo = 0
        self._ferramentas_turno = 0
        self._barreira_ferramentas_ativa = False
        self._ferramentas_pendentes = 0
        self._resultados_ferramentas = []
        self._ferramentas_pills.clear()

        self._hen = henManager()
        self._hen.carregar(raiz)
        self._hen_interrogacao = HenInterrogacaoManager()
        self._hen_interrogacao.carregar(raiz)

        self._chat.carregar_arquivos_projeto({})
        self._chat.limpar()
        self._chat.set_digitando(False)
        self._set_status(None, "")
        self.hen_disponivel.emit(False)
        self._atualizar_tokens()
        log.ok("painel_ia.py", "zerar_estado_ia", "Estado da IA zerado")
        return True
    def _iniciar_leitura_projeto(
        self, raiz: pathlib.Path, geracao: int | None = None
    ) -> None:
        """Lê o projeto somente durante a preparação lazy da primeira mensagem."""
        antigo = getattr(self, "_projeto_leitor_thread", None)
        if antigo is not None:
            try:
                antigo.quit()
            except RuntimeError:
                pass

        # Sem parent: a thread roda fora do ciclo de vida do painel e fica
        # protegida por _threads_leitor_projeto ate finished.
        thread = QThread()
        worker = _LeitorProjetoWorker(raiz, geracao)
        self._projeto_leitor_thread = thread
        self._projeto_leitor_worker = worker
        _threads_leitor_projeto.add(thread)
        worker.moveToThread(thread)
        thread.finished.connect(worker.deleteLater)
        thread.started.connect(worker.rodar)
        _task = diagnostico_workers.nova_task(
            "PROJECT_READ",
            turn_id=self._diag_turn_id,
            pipeline_stage="PROJECT_READ",
            project_root=raiz,
        )
        diagnostico_workers.bind(
            _task, worker, thread, component="PROJECT_READ",
            pipeline_stage="PROJECT_READ", turn_id=self._diag_turn_id,
            project_root=raiz,
        )
        diagnostico_workers.start_requested(
            _task, "PROJECT_READ", self._diag_turn_id, source="project_prepare"
        )
        worker.concluido.connect(
            self._ao_projeto_lido,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.concluido.connect(thread.quit)

        def limpar(t=thread, w=worker):
            diagnostico_workers.finished(
                _task, "PROJECT_READ", self._diag_turn_id, source="qt"
            )
            _threads_leitor_projeto.discard(t)
            if getattr(self, "_projeto_leitor_thread", None) is t:
                self._projeto_leitor_thread = None
                self._projeto_leitor_worker = None
            try:
                t.deleteLater()
            except RuntimeError:
                pass

        thread.finished.connect(limpar)
        thread.start()

    def _iniciar_preparacao_ia(self) -> None:
        """Dispara a preparação pesada da IA após uma ação explícita do usuário."""
        if self._ia_preparada or self._ia_preparando:
            return
        if not self._raiz:
            self._chat.append_mensagem(
                "sistema", "Abra um projeto antes de enviar uma mensagem."
            )
            self._mensagem_pendente_preparacao = None
            self._arquivos_pendentes_preparacao.clear()
            self._contextos_pendentes_preparacao.clear()
            return

        self._ia_preparando = True
        self._geracao_preparacao += 1
        geracao = self._geracao_preparacao
        self._set_status("mdi.cog", "Preparando a IA...", "R")
        self._chat.set_status_agente("Preparando contexto do projeto...")
        self._chat.set_digitando(True)
        log.info(
            "painel_ia.py",
            "_iniciar_preparacao_ia",
            f"preparação lazy iniciada para {self._raiz}",
        )
        self._iniciar_leitura_projeto(self._raiz, geracao)

    @Slot(object, object, object)
    def _ao_projeto_lido(
        self,
        raiz: pathlib.Path,
        arquivos: dict[str, str],
        geracao: int | None = None,
    ) -> None:
        if (
            raiz != self._raiz
            or (geracao is not None and geracao != self._geracao_preparacao)
            or not self._ia_preparando
        ):
            return
        self._arquivos_projeto = arquivos
        self._chat.carregar_arquivos_projeto(arquivos)
        # Apenas detecta a disponibilidade da biblioteca. A compilação real
        # e a criação do checkpointer acontecem dentro do GrafoWorker, depois
        # que a primeira mensagem já disparou a IA.
        try:
            import langgraph  # noqa: F401
            self._grafo_lazy = True
            log.info(
                "painel_ia.py",
                "_ao_projeto_lido",
                "LangGraph disponível — compilação ficará no worker da IA",
            )
        except ImportError:
            self._grafo_lazy = False
        log.info(
            "painel_ia.py",
            "_ao_projeto_lido",
            "fronteira 01 — antes de _iniciar_faiss_index",
        )
        self._iniciar_faiss_index(raiz, arquivos)
        log.info(
            "painel_ia.py",
            "_ao_projeto_lido",
            "fronteira 02 — depois de _iniciar_faiss_index",
        )
        log.info(
            "painel_ia.py",
            "_ao_projeto_lido",
            "fronteira 03 — antes de iniciar preparação de contexto",
        )
        self._iniciar_preparacao_contexto(raiz, arquivos, geracao)
        log.info(
            "painel_ia.py",
            "_ao_projeto_lido",
            "fronteira 04 — depois de iniciar preparação de contexto",
        )

    def _iniciar_preparacao_contexto(
        self,
        raiz: pathlib.Path,
        arquivos: dict[str, str],
        geracao: int | None,
    ) -> None:
        """Executa histórico e índice AST em thread separada."""
        thread = QThread()
        worker = _PreparadorIAWorker(
            raiz,
            arquivos,
            self._caminho_historico(),
            geracao,
        )
        self._preparacao_thread = thread
        self._preparacao_worker = worker
        _preparacoes_ia_ativas.add((thread, worker))
        worker.moveToThread(thread)
        thread.finished.connect(worker.deleteLater)
        thread.started.connect(worker.rodar)
        _task = diagnostico_workers.nova_task(
            "MEMORY",
            turn_id=self._diag_turn_id,
            pipeline_stage="MEMORY",
            project_root=raiz,
        )
        diagnostico_workers.bind(
            _task, worker, thread, component="MEMORY",
            pipeline_stage="MEMORY", turn_id=self._diag_turn_id,
            project_root=raiz,
        )
        diagnostico_workers.start_requested(
            _task, "MEMORY", self._diag_turn_id, source="project_prepare"
        )
        worker.concluido.connect(
            self._ao_contexto_preparado,
            Qt.ConnectionType.QueuedConnection,
        )
        worker.concluido.connect(thread.quit)

        def limpar(t=thread, w=worker):
            diagnostico_workers.finished(
                _task, "MEMORY", self._diag_turn_id, source="qt"
            )
            _preparacoes_ia_ativas.discard((t, w))
            if getattr(self, "_preparacao_thread", None) is t:
                self._preparacao_thread = None
                self._preparacao_worker = None
            try:
                t.deleteLater()
            except RuntimeError:
                pass

        thread.finished.connect(limpar)
        thread.start()

    @Slot(object, object, str, object)
    def _ao_contexto_preparado(
        self,
        raiz: pathlib.Path,
        historico: list[dict],
        indice: str,
        geracao: int | None,
    ) -> None:
        """Finaliza a preparação no GUI thread usando dados já calculados."""
        _inicio_contexto = time.perf_counter()
        log.info(
            "painel_ia.py",
            "_ao_contexto_preparado",
            "entrada detalhada"
            f" | thread={threading.current_thread().name}"
            f"#{threading.get_ident()}"
            f" | historico={len(historico)}"
            f" | indice_chars={len(indice or '')}",
        )
        if (
            raiz != self._raiz
            or (geracao is not None and geracao != self._geracao_preparacao)
            or not self._ia_preparando
        ):
            return

        self._contexto_indice_projeto = indice
        self.historico_chat = []
        log.info(
            "painel_ia.py",
            "_ao_contexto_preparado",
            "fronteira detalhada 01 — antes de _montar_system_prompt",
        )
        self._montar_system_prompt(indice_projeto=indice)
        log.info(
            "painel_ia.py",
            "_ao_contexto_preparado",
            "fronteira detalhada 02 — depois de _montar_system_prompt"
            f" | duração_ms={(time.perf_counter() - _inicio_contexto) * 1000:.1f}",
        )
        if historico:
            self.historico_chat.extend(historico)

        n_hist = len([m for m in self.historico_chat if m["role"] != "system"])
        if n_hist > 0:
            log.info(
                "painel_ia.py",
                "_ao_contexto_preparado",
                "fronteira 05 — antes de mostrar_continuacao",
            )
            self._chat.mostrar_continuacao(n_hist, str(raiz))
            log.info(
                "painel_ia.py",
                "_ao_contexto_preparado",
                "fronteira 06 — depois de mostrar_continuacao",
            )
        else:
            log.info(
                "painel_ia.py",
                "_ao_contexto_preparado",
                "fronteira 05 — antes de mostrar_boas_vindas",
            )
            self._chat.mostrar_boas_vindas(len(self._arquivos_projeto), str(raiz))
            log.info(
                "painel_ia.py",
                "_ao_contexto_preparado",
                "fronteira 06 — depois de mostrar_boas_vindas",
            )
        self._ia_preparando = False
        self._ia_preparada = True
        self._set_status(None, "")
        self._chat.set_digitando(False)
        log.info(
            "painel_ia.py",
            "_ao_contexto_preparado",
            "fronteira 07 — preparação marcada como concluída",
        )
        log.ok(
            "painel_ia.py",
            "_ao_contexto_preparado",
            f"preparação lazy concluída ({len(self._arquivos_projeto)} arquivo(s))"
            f" | duração_ms={(time.perf_counter() - _inicio_contexto) * 1000:.1f}",
        )

        mensagem = self._mensagem_pendente_preparacao
        arquivos_mensagem = list(self._arquivos_pendentes_preparacao)
        contextos_mensagem = [
            dict(contexto) for contexto in self._contextos_pendentes_preparacao
        ]
        self._mensagem_pendente_preparacao = None
        self._arquivos_pendentes_preparacao.clear()
        self._contextos_pendentes_preparacao.clear()
        if mensagem:
            log.info(
                "painel_ia.py",
                "_ao_contexto_preparado",
                "fronteira 08 — antes de _processar_mensagem_pronta",
            )
            self._processar_mensagem_pronta(
                mensagem, arquivos_mensagem, contextos_mensagem
            )
            log.info(
                "painel_ia.py",
                "_ao_contexto_preparado",
                "fronteira 09 — depois de _processar_mensagem_pronta",
            )

    # ── Histórico em disco ────────────────────────────────────────────────────

    def _caminho_historico(self):
        # N-04 fix: chat_historico.json fica em .hen/ia/ (pasta_ia)
        pasta = self._hen.pasta_ia() or self._hen.pasta()
        if pasta:
            return pasta / "chat_historico.json"
        return None

    # ⚠️  except genérico vazio
    def _salvar_historico_disco(self):
        path = self._caminho_historico()
        if not path:

            return

        try:
            salvar = [m for m in self.historico_chat if m["role"] != "system"][-200:]
            path.write_text(
                json.dumps(salvar, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception as exc:
            log.erro("painel_ia.py", "_salvar_historico_disco", str(exc))

    def _carregar_historico_disco(self):
        path = self._caminho_historico()
        if not path or not path.exists():
            self.historico_chat = []
            self._montar_system_prompt()   # FIX: monta contexto mesmo para projeto novo
            return

        try:
            dados = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(dados, list) and dados:
                self.historico_chat = []
                self._montar_system_prompt()
                self.historico_chat.extend(dados)
            else:
                self.historico_chat = []
                self._montar_system_prompt()   # FIX: histórico vazio também precisa de contexto
        except Exception:
            self.historico_chat = []
            self._montar_system_prompt()   # FIX: erro ao ler disco também precisa de contexto

    # ── System prompt ─────────────────────────────────────────────────────────

    def _bloco_projeto_ativo(self) -> str:
        """Gera o bloco PROJETO ATIVO para o system prompt."""
        if not self._raiz or not self._arquivos_projeto:

            return ""

        nome = self._raiz.name
        n = len(self._arquivos_projeto)
        # Gera árvore de pastas a partir dos caminhos indexados
        pastas: set[str] = set()
        for abs_path in self._arquivos_projeto:
            try:
                rel = pathlib.Path(abs_path).relative_to(self._raiz)
                for parent in rel.parents:
                    s = str(parent)
                    if s not in (".", ""):
                        pastas.add(s)
            except ValueError:
                pass
        arvore = sorted(pastas)[:30]  # máx 30 pastas
        if arvore:
            arvore_txt = "\n".join(f"  {p}/" for p in arvore)
        else:
            arvore_txt = "  (apenas arquivos na raiz)"
        sep = "═" * 40

        # Detecta se o projeto tem documentação gerada pelo _NUCLEO_
        _doc_proj = self._raiz / "_NUCLEO_" / "_DOC_PROJETO.txt"
        _doc_alt  = self._raiz / "nucleo"   / "_DOC_PROJETO.txt"
        _tem_doc  = _doc_proj.exists() or _doc_alt.exists()

        if _tem_doc:
            _modo = (
                f"\nDocumentação do _NUCLEO_ disponível — use-a para entender o projeto em profundidade.\n"
            )
        else:
            _modo = (
                f"\nMODO BOOTSTRAP — este projeto ainda não tem documentação gerada.\n"
                f"Seu papel: ajudar o usuário a construir o projeto do zero, de forma natural.\n"
                f"Converse, crie arquivos, monte a estrutura conforme o usuário for pedindo.\n"
                f"O _NUCLEO_ gerará a documentação formal depois que o esqueleto estiver pronto.\n"
            )

        return (
            f"{sep}\n"
            f"PROJETO ATIVO\n"
            f"{sep}\n"
            f"Nome    : {nome}\n"
            f"Raiz    : {self._raiz}\n"
            f"Arquivos: {n} indexados\n"
            f"\nEstrutura de pastas:\n{arvore_txt}\n"
            f"{_modo}"
            f"Quando o usuário disser 'o projeto', use o que está aqui.\n"
            f"Para criar/mover arquivos: use Raiz acima como referência.\n"
            f"Antes de mover ou deletar arquivo existente: confirme com o usuário.\n"
        )

    # ⚠️  except genérico vazio
    def _montar_system_prompt(self, indice_projeto: str | None = None):
        try:
            from .ferramentas.ias_autonomia import (
                bloco_repositorio_e_ferramentas,
            )
            _topo = bloco_repositorio_e_ferramentas(
                self._raiz,
                self._arquivos_projeto or {},
            )
        except Exception as exc:
            log.erro(
                "painel_ia.py",
                "_montar_system_prompt",
                f"contexto obrigatório: {exc}",
            )
            _topo = ""
        sys_content = (_topo + "\n\n" if _topo else "") + _SYSTEM_BASE
        # _INFRA_CONHECIMENTO_ — só injeta quando o projeto ativo é o próprio hen-ia
        _e_projeto_hen = (
            self._raiz is not None
            and os.path.isdir(os.path.join(str(self._raiz), '_INFRA_CONHECIMENTO_'))
        )
        if _e_projeto_hen:
            _infra = _ler_infra_conhecimento()
            if _infra:
                sys_content += '\n\n## Base de conhecimento da IDE\n' + _infra
        bloco_ativo = self._bloco_projeto_ativo()
        if bloco_ativo:
            sys_content += "\n\n" + bloco_ativo
        if self.config.get("system_prompt", "").strip():
            sys_content += "\n\n## Instruções adicionais\n" + self.config["system_prompt"]
        hen_txt = self._hen.para_system_prompt()
        if hen_txt:
            sys_content += "\n\n" + hen_txt
        if self._nucleo_proj:
            try:
                nucleo_ctx = self._nucleo_proj.para_system_prompt()
                if nucleo_ctx:
                    sys_content += "\n\n## Contexto do Núcleo\n" + nucleo_ctx
            except Exception as exc:
                log.erro("painel_ia.py", "_montar_system_prompt", str(exc))
        if self._raiz and self._arquivos_projeto:
            if indice_projeto is None:
                ctx = resumo_para_ia(self._arquivos_projeto, self._raiz, self._hen)
            else:
                ctx = indice_projeto
            if ctx:
                sys_content += "\n\n## Índice do projeto\n" + ctx
        try:
            from .ferramentas.ias_autonomia import bloco_autonomia as _bloco_auto
            _auto = _bloco_auto(self._raiz, self._arquivos_projeto or {})
            if _auto:
                sys_content += "\n\n" + _auto
        except Exception as _exc:
            log.erro("painel_ia.py", "_montar_system_prompt", f"autonomia: {_exc}")
        self.historico_chat.insert(0, {"role": "system", "content": sys_content})

    # ── Envio de mensagem ─────────────────────────────────────────────────────

    def _enviar_mensagem(
        self,
        texto: str,
        arquivos: list[str] | None = None,
        contextos: list[dict] | None = None,
    ):
        arquivos = list(arquivos or [])
        contextos = [dict(item) for item in (contextos or [])]
        from .ias_Config import provedor_para_papel as _ppp
        _lista_prov = _ppp("principal")
        if _lista_prov:
            _cfg_prov = _lista_prov[0]
            if _cfg_prov.get("tipo") != "interna" and not _cfg_prov.get("chave", "").strip():
                self._chat.append_mensagem(
                    "sistema",
                    f"⚠ Chave API não configurada para '{_cfg_prov.get('nome', 'IA selecionada')}'. "
                    "Clique em ⚙ para configurar."
                )

                return

        else:
            # Nenhum provedor configurado no novo sistema
            self._chat.append_mensagem(
                "sistema",
                "⚠ Nenhuma IA configurada.\n"
                "Clique em ⚙ na barra de ferramentas para adicionar um provedor."
            )

            return

        # O input continua disponível durante toda a geração. Ao confirmar
        # outra mensagem, guardamos texto e anexos como uma unidade para que
        # o próximo turno não reentre no worker atual.
        if (
            self.ia_respondendo
            or self._ia_preparando
            or self._mensagem_drenagem_programada
        ):
            self._mensagens_pendentes.append((texto, arquivos, contextos))
            self._chat.append_mensagem(
                "sistema",
                f"Mensagem adicionada à fila ({len(self._mensagens_pendentes)} pendente(s)).",
            )
            return

        if (
            not self._contexto_web_pendente
            and mensagem_pede_contexto_web(texto)
        ):
            diagnostico_workers.event(
                "WEB_CONTEXT_REQUESTED",
                component="IA",
                task="web-context",
                pipeline_stage="WEB_CONTEXT",
            )
            if not self._anexar_pagina_web_ativa():
                return

        # A primeira mensagem é o gatilho explícito para toda a preparação
        # pesada da IA. A mensagem permanece pendente e só entra no histórico
        # depois que leitura, grafo e contexto inicial estiverem prontos.
        if not self._ia_preparada:
            if self._ia_preparando:
                return
            self._mensagem_pendente_preparacao = texto
            self._arquivos_pendentes_preparacao = arquivos
            self._contextos_pendentes_preparacao = contextos
            self._iniciar_preparacao_ia()
            return

        self._diag_turn_id = diagnostico_workers.novo_turno()
        diagnostico_workers.event(
            "TURN_RECEIVED",
            component="IA",
            turn_id=self._diag_turn_id,
            pipeline_stage="IA_MAIN",
            chars=len(texto or ""),
        )

        self._processar_mensagem_pronta(texto, arquivos, contextos)

    def _formatar_contextos_chat(self, contextos: list[dict]) -> str:
        blocos = []
        for contexto in contextos:
            tipo = str(contexto.get("tipo") or "contexto")
            titulo = str(contexto.get("titulo") or tipo)
            caminho = contexto.get("caminho")
            linhas = contexto.get("linhas")
            conteudo = contexto.get("conteudo")
            caminho_exibido = ""
            if caminho:
                caminho_exibido = str(caminho)
                if self._raiz:
                    try:
                        caminho_exibido = pathlib.Path(caminho).resolve().relative_to(
                            self._raiz.resolve()
                        ).as_posix()
                    except (OSError, ValueError):
                        pass
                if conteudo is None and os.path.isfile(caminho):
                    try:
                        conteudo = pathlib.Path(caminho).read_text(
                            encoding="utf-8", errors="replace"
                        )
                    except OSError as exc:
                        conteudo = f"[Falha ao ler o arquivo: {exc}]"

            linhas_txt = ""
            if isinstance(linhas, (tuple, list)) and len(linhas) == 2:
                linhas_txt = f"{linhas[0]}-{linhas[1]}"
            elif linhas:
                linhas_txt = str(linhas)

            cabecalho = f"### {tipo}: {titulo}"
            if caminho_exibido:
                cabecalho += f"\nCaminho: `{caminho_exibido}`"
            if linhas_txt:
                cabecalho += f"\nLinhas: {linhas_txt}"
            if conteudo is None:
                blocos.append(cabecalho)
                continue
            extensao = pathlib.Path(caminho or titulo).suffix.lstrip(".")
            linguagem = extensao if extensao.isalnum() else ""
            blocos.append(
                f"{cabecalho}\n```{linguagem}\n{conteudo}\n```"
            )
        return "\n\n".join(blocos)

    # ⚠️  função grande (60 linhas) | except genérico vazio
    def _processar_mensagem_pronta(
        self,
        texto: str,
        arquivos: list[str] | None = None,
        contextos: list[dict] | None = None,
    ):
        """Processa uma mensagem depois que o contexto lazy ficou disponível."""
        if self.ia_respondendo:
            self._mensagens_pendentes.append(
                (texto, list(arquivos or []), [dict(item) for item in (contextos or [])])
            )
            return

        if not self._diag_turn_id:
            self._diag_turn_id = diagnostico_workers.novo_turno()

        log.info(
            "painel_ia.py",
            "_processar_mensagem_pronta",
            "fronteira 01 — entrada",
        )
        if not self.historico_chat:
            log.info(
                "painel_ia.py",
                "_processar_mensagem_pronta",
                "fronteira 02 — antes de _montar_system_prompt",
            )
            self._montar_system_prompt()
            log.info(
                "painel_ia.py",
                "_processar_mensagem_pronta",
                "fronteira 03 — depois de _montar_system_prompt",
            )
        texto_final = self._resolver_ver(texto)

        if self._contexto_web_pendente:
            texto_final += (
                "\n\nContexto web anexado pelo usuário:\n\n"
                + self._contexto_web_pendente
            )
            self._contexto_web_pendente = ""

        # Anexos enviados com a mensagem são incorporados ao mesmo turno.
        # Antes, dois sinais independentes podiam iniciar duas gerações
        # concorrentes: uma para os arquivos e outra para o texto.
        if arquivos:
            partes, nomes = [], []
            for caminho in arquivos:
                try:
                    nome = pathlib.Path(caminho).name
                    conteudo = pathlib.Path(caminho).read_text(
                        encoding="utf-8", errors="replace"
                    )
                    partes.append(f"[Arquivo: {nome}]\n```\n{conteudo}\n```")
                    nomes.append(nome)
                except Exception as exc:
                    partes.append(f"[Erro ao ler {caminho}: {exc}]")
            if partes:
                texto_final += (
                    "\n\nArquivos anexados para contexto:\n\n"
                    + "\n\n".join(partes)
                )
                self._chat.append_mensagem(
                    "sistema",
                    f"{', '.join(nomes) if nomes else 'Anexos'} — contexto anexado.",
                )

        contexto_chat = self._formatar_contextos_chat(list(contextos or []))
        if contexto_chat:
            texto_final += "\n\nContextos anexados pelo usuário:\n\n" + contexto_chat

        self._ultima_msg_usuario = texto
        self.historico_chat.append({"role": "user", "content": texto_final})
        self._iniciar_loop_agente()
        self._chat.append_mensagem("user", texto)
        self._ia_iter = 0   # IMP-07: reset a cada nova mensagem do usuário
        self._ferramentas_turno = 0
        self._hen_run_comandos_turno.clear()
        log.info(
            "painel_ia.py",
            "_processar_mensagem_pronta",
            "fronteira 04 — antes de _iniciar_ia",
        )
        self._iniciar_ia()
        log.info(
            "painel_ia.py",
            "_processar_mensagem_pronta",
            "fronteira 05 — depois de _iniciar_ia",
        )

    def _drenar_mensagens_pendentes(self) -> None:
        """Entrega uma mensagem enfileirada somente após o turno terminar."""
        if (
            not self._mensagens_pendentes
            or self.ia_respondendo
            or self._ia_preparando
            or self._mensagem_drenagem_programada
        ):
            return
        texto, arquivos, contextos = self._mensagens_pendentes.pop(0)
        self._mensagem_drenagem_programada = True
        self._geracao_drenagem_mensagens += 1
        geracao = self._geracao_drenagem_mensagens
        raiz = self._raiz
        from PySide6.QtCore import QTimer
        # Sai do callback de finished/hen? antes de iniciar outro worker.

        def despachar():
            if geracao != self._geracao_drenagem_mensagens:
                return
            self._mensagem_drenagem_programada = False
            if raiz != self._raiz:
                return
            if self.ia_respondendo or self._ia_preparando:
                self._mensagens_pendentes.insert(0, (texto, arquivos, contextos))
                return
            self._enviar_mensagem(texto, arquivos, contextos)

        QTimer.singleShot(0, despachar)

    # ── Injeção de arquivos (drag & drop / 📎) ────────────────────────────────

    # ── Leitura automática de arquivo mencionado no chat ─────────────

    def _auto_injetar_arquivos(self, texto: str) -> tuple[str, list[str]]:
        """Detecta nomes de .py/.json/.md etc. no texto do usuário e injeta
        o conteúdo real como contexto extra — sem modificar o disco."""
        if not self._raiz or not self._arquivos_projeto:

            return texto, []

        mencionados = _RE_ARQUIVO_MENCIONADO.findall(texto)
        if not mencionados:

            return texto, []

        injetados: list[str] = []
        extras:    list[str] = []
        vistos:    set[str]  = set()
        for nome_m in mencionados:
            alvo = pathlib.Path(nome_m).name.lower()
            if alvo in vistos:
                continue
            achado_abs: str | None = None
            for abs_path in self._arquivos_projeto:
                if pathlib.Path(abs_path).name.lower() == alvo:
                    achado_abs = abs_path
                    break
            if not achado_abs:
                continue
            vistos.add(alvo)
            conteudo = self._arquivos_projeto.get(achado_abs, "")
            if not conteudo:
                try:
                    conteudo = pathlib.Path(achado_abs).read_text(
                        encoding="utf-8", errors="replace"
                    )
                except Exception:
                    continue
            rel = pathlib.Path(achado_abs).name
            extras.append(f"[Arquivo: {rel}]\n```\n{conteudo}\n```")
            injetados.append(rel)
        if extras:
            texto = texto + "\n\n" + "\n\n".join(extras)

        return texto, injetados

    def _injetar_arquivos(self, caminhos: list[str]):
        if not self.historico_chat:
            self._montar_system_prompt()
        partes, nomes = [], []
        for c in caminhos:
            try:
                conteudo = pathlib.Path(c).read_text(encoding="utf-8", errors="replace")
                nome = pathlib.Path(c).name
                partes.append(f"[Arquivo: {nome}]\n```\n{conteudo}\n```")
                nomes.append(nome)
            except Exception as e:
                partes.append(f"[Erro ao ler {c}: {e}]")

        if partes:
            self.historico_chat.append({
                "role": "user",
                "content": "Arquivos para contexto:\n\n" + "\n\n".join(partes)
                            + "\n\nAnalise esses arquivos e me diga o que está acontecendo."
            })
            self._chat.append_mensagem("sistema", f"{', '.join(nomes)} \u2014 analisando...")
            self._iniciar_ia()

    def _injetar_arquivo_projeto(self, caminho: str):
        if not self.historico_chat:
            self._montar_system_prompt()
        nome = pathlib.Path(caminho).name
        conteudo = self._arquivos_projeto.get(caminho, "")
        if not conteudo:
            try:
                conteudo = pathlib.Path(caminho).read_text(encoding="utf-8", errors="replace")
            except Exception as e:
                self._chat.append_mensagem("sistema", f"erro: {nome}: {e}")

                return

        self.historico_chat.append({
            "role": "user",
            "content": f"[Arquivo: {nome}]\n```\n{conteudo}\n```"
        })

    # ── Salvar arquivos gerados pela IA ───────────────────────────────────────

    # ⚠️  função grande (86 linhas)
    def _salvar_arquivos_da_resposta(self, resposta: str) -> list[str]:
        if not self._raiz:

            return []

        # 1. Coleta o que seria salvo — sem tocar no disco ainda
        a_salvar: list[tuple] = []
        for match in _RE_ARQUIVO_GERADO.finditer(resposta):
            # WinError 123 — pular blocos de shell e caminhos inválidos
            if match.group(1).lower() in _SHELLS_IA:
                continue
            linha_caminho = match.group(2).strip()
            conteudo = match.group(3)
            linha_caminho = re.sub(r"^#\s*📁?\s*", "", linha_caminho).strip()
            if not re.search(r"\.\w{1,6}$", linha_caminho):
                continue
            # Rejeitar caminhos com espaços (comando de shell) ou chars inválidos Windows
            if " " in linha_caminho or any(c in linha_caminho for c in ":*?<>|"):
                continue
            caminho_rel = linha_caminho.lstrip("/\\")
            caminho_abs = self._raiz / caminho_rel
            a_salvar.append((caminho_rel, caminho_abs, conteudo))

        if not a_salvar:

            return []

        # 2. Modal de confirmação antes de gravar qualquer arquivo
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup
        nomes_html = "<br>".join(f"&nbsp;&nbsp;• {rel}" for rel, _, _ in a_salvar)
        if not HenPopup.confirmar(
            "Salvar arquivos da IA?",
            f"A IA quer salvar <b>{len(a_salvar)}</b> arquivo(s):<br><br>{nomes_html}",
            informativo="Um backup automático será criado em .hen/backups/ antes de sobrescrever.",
            parent=self,
        ):
            self._chat.append_mensagem("sistema", "Salvamento cancelado pelo usu\u00e1rio.")
            return []

        # 3. Backup automático + gravação
        import shutil, datetime
        salvos = []
        for caminho_rel, caminho_abs, conteudo in a_salvar:
            try:
                caminho_abs.parent.mkdir(parents=True, exist_ok=True)
                # Backup automático se arquivo já existe — salvo em .hen/backups/
                if caminho_abs.exists():
                    pasta_bak = self._raiz / ".hen" / "backups"
                    pasta_bak.mkdir(parents=True, exist_ok=True)
                    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                    shutil.copy2(
                        caminho_abs,
                        pasta_bak / f"{caminho_abs.stem}.{ts}{caminho_abs.suffix}.bak"
                    )
                caminho_abs.write_text(conteudo, encoding="utf-8")
                salvos.append(caminho_rel)
            except Exception as e:
                self._chat.append_mensagem("sistema", f"erro ao salvar {caminho_rel}: {e}")

        return salvos

    # ── Ferramentas autônomas: HEN-CRIAR / HEN-DELETAR / HEN-LER / HEN-RUN ─

    # ── Integração com GerenciadorTema e GerenciadorConfigurar ───────────────────

    def atualizar_tema(self, tema: dict):
        """Chamado pelo GerenciadorTema no hot-reload do thema.json."""
        ia = tema.get("painel_ia", {})
        fundo_cab = ia.get("fundo_cabecalho", "#0d0d0d")
        texto_dest = ia.get("texto_destaque", "#4a90d9")

        from CONFIGURA_ import FONTE_IA, FONTE_IA_FALLBACK
        from CONFIGURA_.gerenciador_configurar import config_global
        cfg    = config_global()
        fonte  = cfg.obter("painel_ia", "fonte", FONTE_IA)
        pt     = cfg.obter("painel_ia", "tamanho_fonte", 9)

        self.setStyleSheet(
            "QFrame#painel_ia { background: transparent; border: none; }"
        )
        self._chat.setStyleSheet("QFrame#painel_chat { border: none; }")

        from PySide6.QtWidgets import QFrame as _QFrame
        hdr_frame = self.findChild(_QFrame, "hdr_ia")
        if hdr_frame:
            hdr_frame.setStyleSheet(f"background:{fundo_cab}; border:none;")
        lbl_titulo = self.findChild(QLabel, "lbl_ia_titulo")
        if lbl_titulo:
            lbl_titulo.setStyleSheet(f"""
                color:{texto_dest};
                font-family:'{fonte}','{FONTE_IA_FALLBACK}';
                font-size:{pt}pt; font-weight:bold;
                letter-spacing:1px; background:transparent;
            """)
        lbl_mem = self.findChild(QLabel, "lbl_ia_mem")
        if lbl_mem:
            lbl_mem.setStyleSheet(f"color:{ia.get('texto_fraco','#888888')}; font-size:{pt}pt; background:transparent;")

        self._chat.atualizar_tema(tema)
        self._atualizar_icones()    # recria ícones do header com nova cor do tema

    def _abrir_config(self):
        self.configuracoes_solicitadas.emit()

    # ⚠️  except genérico vazio
    def _limpar_chat(self): # Para o worker ANTES de destruir os widgets do chat
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import HenPopup  # N-03
        if not HenPopup.confirmar(
            "Limpar conversa",
            "Apagar todo o histórico do chat?",
            informativo="O arquivo resumo.md <b>não</b> é afetado.",
            parent=self,
        ):
            return
        self._contexto_web_pendente = ""
        if self.ia_respondendo:
            self._parar_ia()
        self._mensagens_pendentes.clear()
        self._mensagem_pendente_preparacao = None
        self._arquivos_pendentes_preparacao.clear()
        self._contextos_pendentes_preparacao.clear()
        self.historico_chat.clear()
        self._ultima_resposta_ia = ""
        self.hen_disponivel.emit(False)
        self._chat.limpar()
        path = self._caminho_historico()
        if path and path.exists():
            try:
                path.unlink()
            except Exception as exc:
                log.erro("painel_ia.py", "_limpar_chat", str(exc))
        self._atualizar_tokens()   # atualiza o contador ⚡ após limpar

    def _abrir_pasta_hen(self):
        pasta = self._hen.pasta()
        if pasta and pasta.exists():
            resultado = (
                self._host.open_path(str(pasta))
                if self._host is not None
                else None
            )
            from _NUCLEO_.contratos import CapabilityUnavailable

            if isinstance(resultado, CapabilityUnavailable):
                self._chat.append_mensagem("sistema", resultado.message)

    def _exportar_markdown(self):
        """Exporta o histórico do chat atual como arquivo .md."""
        msgs = [m for m in self.historico_chat if m["role"] != "system"]
        if not msgs:
            self._chat.append_mensagem("sistema", "⚠ Nenhuma mensagem para exportar.")

            return

        from PySide6.QtWidgets import QFileDialog
        import datetime
        nome_padrao = f"chat_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
        if self._raiz:
            nome_padrao = str(self._raiz / nome_padrao)

        caminho, _ = QFileDialog.getSaveFileName(
            self, "Exportar chat como Markdown", nome_padrao, "Markdown (*.md)"
        )
        if not caminho:

            return

        linhas = [
            f"# Chat hen IA\n\n",
            f"_Exportado em {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')}_\n\n",
            "---\n\n",
        ]
        for msg in msgs:
            role = msg["role"]
            content = msg.get("content", "")
            if role == "user":
                linhas.append(f"## 🧑 Você\n\n{content}\n\n")
            elif role == "assistant":
                linhas.append(f"## 🤖 IA\n\n{content}\n\n")
            linhas.append("---\n\n")

        try:
            pathlib.Path(caminho).write_text("".join(linhas), encoding="utf-8")
            nome = pathlib.Path(caminho).name
            self._chat.append_mensagem("sistema", f"Chat exportado: {nome}")
            log.ok("painel_ia.py", "_exportar_markdown", f"exportado → {nome}")
        except Exception as e:
            self._chat.append_mensagem("sistema", f"erro ao exportar: {e}")
            log.erro("painel_ia.py", "_exportar_markdown", str(e))

    def _atualizar_tokens(self):
        """Estima tokens no contexto (chars / 4) e atualiza o label no header."""
        if not hasattr(self, "_lbl_tokens"):

            return

        total_chars = sum(len(m.get("content", "")) for m in self.historico_chat)
        tok = total_chars // 4
        if tok < 1000:
            txt = f"  ~{tok} tok"
        elif tok < 1_000_000:
            txt = f"  ~{tok/1000:.1f}k tok"
        else:
            txt = f"  ~{tok/1_000_000:.1f}M tok"
        self._lbl_tokens.setText(txt)

    # ⚠️  função grande (62 linhas)
    def injetar_contexto_terminal(self, conteudo: str, origem: str, arquivo_exec: str = "", codigo_fonte: str = ""):
        """Injeta saída do terminal/run e dispara análise automática da IA."""
        if self.ia_respondendo:
            # IA ocupada — guarda a última injeção para disparar quando terminar
            self._injecao_pendente = (conteudo, origem, arquivo_exec, codigo_fonte)
            self._chat.append_mensagem(
                "sistema",
                f"⏳ {origem} — IA ocupada, será analisado ao terminar..."
            )

            return

        self._injecao_pendente = None
        if not self.historico_chat:
            self._montar_system_prompt()

        partes = []
        if arquivo_exec:
            nome_arq = os.path.basename(arquivo_exec)
            partes.append(f"Arquivo executado: `{nome_arq}`\nCaminho completo: {arquivo_exec}")
        if codigo_fonte:
            partes.append(f"Código-fonte atual:\n```python\n{codigo_fonte}\n```")
        partes.append(f"Saída do terminal ({origem}):\n```\n{conteudo}\n```")
        nome_patch = os.path.basename(arquivo_exec) if arquivo_exec else "arquivo.py"
        # Detecta se o mesmo erro já apareceu antes nesta conversa
        _msgs_anteriores = [m["content"] for m in self.historico_chat
                            if m["role"] in ("user", "assistant")]
        _erro_repetido = sum(
            1 for m in _msgs_anteriores
            if "Traceback" in m or "Error" in m
        ) >= 2
        _aviso_repeticao = (
            "\n⚠ ATENÇÃO: Este é o mesmo tipo de erro que já ocorreu antes.\n"
            "Siga a seção DIAGNÓSTICO DE ERRO REPETIDO — investigue a causa raiz\n"
            "antes de propor mais um HEN-PATCH com a mesma abordagem.\n"
        ) if _erro_repetido else ""
        partes.append(
            f"Analise o código e a saída acima e responda assim:{_aviso_repeticao}\n"
            f"\n"
            f"Se houver ERRO:\n"
            f"1. Explique o problema em 1-2 frases simples.\n"
            f"2. Se já tentou corrigir antes sem sucesso, investigue a causa raiz\n"
            f"   (biblioteca com bug, versão errada, etc.) antes de gerar patch.\n"
            f"3. Gere um HEN-PATCH com a correção (use o nome real: {nome_patch}).\n"
            f"   Não espere eu pedir — já corrija diretamente.\n"
            f"\n"
            f"Se o output for CORRETO (sem erro):\n"
            f"Confirme em 1 frase que está funcionando e explique o que o código fez."
        )
        self.historico_chat.append({
            "role": "user",
            "content": "\n\n".join(partes)
        })
        nome_label = os.path.basename(arquivo_exec) if arquivo_exec else origem
        self._chat.append_mensagem(
            "sistema",
            f"{nome_label} \u2014 {len(conteudo)} chars \u2014 analisando..."
        )
        # Garante que hen? possa disparar também para runs do terminal
        if not self._ultima_msg_usuario:
            self._ultima_msg_usuario = f"[run: {nome_label}]"
        self._iniciar_ia()
