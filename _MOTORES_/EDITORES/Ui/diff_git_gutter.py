# 📁 _MOTORES_.EDITORES/Ui/diff_git_gutter.py
# -*- coding: utf-8 -*-
"""
ThreadDiffGutter — executa 'git diff HEAD -- <arquivo>' em background
e emite o mapeamento linha→tipo para a AreaNumerosLinha.

Uso:
    t = ThreadDiffGutter(arquivo, projeto_path, parent=editor)
    t.diff_pronto.connect(editor.area_numeros.set_git_changes)
    # NÃO conectar t.finished → t.deleteLater (BUG-202807-05/07): race condition.
    # Com parent=editor, Qt gerencia destruição via hierarquia pai-filho.
    t.start()
"""
import subprocess
from PySide6.QtCore import QObject, QRunnable, Signal
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import bind, event, weak_editor
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console
_ARQ = "diff_git_gutter.py"


class _SinaisDiffGutter(QObject):
    """
    QObject portador dos sinais de _RunnableDiffGutter.
    QRunnable não herda de QObject — sinais precisam de objeto separado.
    Caller guarda referência a este objeto até receber ambos os sinais.
    """
    diff_pronto   = Signal(object)  # dict[int, str] linha_1based: "added"|"modified"|"deleted"
    hunks_prontos = Signal(object)  # list[dict] hunks com linhas removidas (popup hover)


class _RunnableDiffGutter(QRunnable):
    """
    Parseia 'git diff HEAD' em background — não bloqueia a UI.

    Fase 1 (QRunnable): pool gerencia ciclo de vida.
    Uso:
        r = _RunnableDiffGutter(arquivo, projeto_path)
        r.signals.diff_pronto.connect(area_numeros.set_git_changes)
        r.signals.hunks_prontos.connect(area_numeros.set_git_hunks)
        QThreadPool.globalInstance().start(r)
        self._signals_diff_gutter = r.signals   # guarda ref dos sinais
    """

    def __init__(self, arquivo: str, projeto_path: str, task: str = "",
                 editor=None, edit_generation: int = 0, editor_host=None):
        super().__init__()
        self.setAutoDelete(True)
        self._arquivo      = arquivo
        self._projeto_path = projeto_path
        self._editor_host  = editor_host
        self.signals = _SinaisDiffGutter()
        self._hen_diag_task = task
        self._hen_diag_component = "DIFF"
        self._hen_diag_editor = weak_editor(editor)
        self._hen_diag_edit_generation = edit_generation
        bind(self.signals, "DIFF", task, editor, edit_generation)

    def run(self):
        event("RUN_ENTER", "DIFF", self._hen_diag_task, obj=self.signals,
              editor=self._hen_diag_editor)
        try:
            if not _git_habilitado(self._editor_host):
                self.signals.diff_pronto.emit({})
                self.signals.hunks_prontos.emit([])
                event("RESULT_EMITTED", "DIFF", self._hen_diag_task,
                      obj=self.signals, editor=self._hen_diag_editor,
                      changes_count=0, git_unavailable=True)
                return
            resultado, hunks = calcular_diff(
                self._arquivo, self._projeto_path, self._editor_host
            )
            self.signals.diff_pronto.emit(resultado)
            self.signals.hunks_prontos.emit(hunks)
            event("RESULT_EMITTED", "DIFF", self._hen_diag_task,
                  obj=self.signals, editor=self._hen_diag_editor,
                  changes_count=len(resultado))
        except Exception as e:
            log.erro(_ARQ, "_RunnableDiffGutter.run",
                     "excecao nao tratada no runnable", str(e))
            self.signals.diff_pronto.emit({})
            self.signals.hunks_prontos.emit([])
            event("RESULT_EMITTED", "DIFF", self._hen_diag_task,
                  obj=self.signals, editor=self._hen_diag_editor,
                  changes_count=0, exception=True)
        finally:
            event("RUN_EXIT", "DIFF", self._hen_diag_task, obj=self.signals,
                  editor=self._hen_diag_editor)

# ──────────────────────────────────────────────────────────────────────────────
# Funções internas
# ──────────────────────────────────────────────────────────────────────────────

def _git_habilitado(editor_host) -> bool:
    """Falha fechada: diff só roda quando o contrato confirma GITS ativo."""
    if editor_host is None:
        return False
    try:
        return bool(editor_host.git_available)
    except Exception:
        return False


def _obter_diff_raw(arquivo: str, projeto_path: str) -> tuple[str, bool | None]:
    """Obtém uma saída Git para alimentar os dois parsers do gutter."""
    cwd = projeto_path or "."
    try:
        proc = subprocess.run(
            ["git", "diff", "HEAD", "--", arquivo],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
            **opcoes_processo_sem_console(capturar_saida=True),
        )
        if proc.stdout.strip():
            return proc.stdout, True

        rastreado = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", arquivo],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=3,
            encoding="utf-8",
            errors="replace",
            **opcoes_processo_sem_console(capturar_saida=True),
        )
        return "", rastreado.returncode == 0
    except FileNotFoundError:
        log.aviso(_ARQ, "_obter_diff_raw", "git não encontrado no PATH (RG-07)")
        return "", None
    except Exception as e:
        log.erro(_ARQ, "_obter_diff_raw", "erro inesperado", str(e))
        return "", None


def calcular_diff(
    arquivo: str, projeto_path: str, editor_host
) -> tuple[dict[int, str], list[dict]]:
    """Lê o diff uma vez e deriva dele as marcas e os hunks."""
    if not _git_habilitado(editor_host):
        return {}, []

    raw, rastreado = _obter_diff_raw(arquivo, projeto_path)
    if raw.strip():
        return _parsear_diff(raw), parsear_hunks(raw)
    if rastreado is not False:
        return {}, []

    try:
        with open(arquivo, encoding="utf-8", errors="replace") as fh:
            linhas = fh.read().splitlines()
        total = len(linhas)
        hunks = [{
            "linhas": list(range(1, total + 1)),
            "removidas": [],
            "adicionadas": linhas,
            "cabecalho": "Arquivo novo",
        }] if total else []
        return {i: "added" for i in range(1, total + 1)}, hunks
    except OSError:
        return {}, []


def _executar_diff(arquivo: str, projeto_path: str, editor_host) -> dict:
    """Compatibilidade: retorna somente o mapa de linhas do diff."""
    return calcular_diff(arquivo, projeto_path, editor_host)[0]


def obter_diff_raw(arquivo: str, projeto_path: str, editor_host) -> str:
    """Compatibilidade: retorna uma saída Git bruta, sem executar o parser."""
    if not _git_habilitado(editor_host):
        return ""
    raw, _ = _obter_diff_raw(arquivo, projeto_path)
    return raw


def _parsear_diff(diff: str) -> dict:
    """
    Parseia unified diff e retorna dict[linha_1based → tipo].

    Regras:
      - Bloco que começa com '-' seguido de '+' → "modified" (substituição)
      - '+' isolado → "added"
      - '-' sem '+' seguinte → marca a posição como "deleted" (triângulo 3px)
    """
    mudancas: dict[int, str] = {}
    linha_nova       = 0
    removidas_hunk   = 0   # quantidade de '-' desde o último contexto

    for linha in diff.splitlines():
        if linha.startswith("@@"):
            removidas_hunk = 0
            try:
                parte      = linha.split("+")[1].split(",")[0].split(" ")[0]
                linha_nova = int(parte)
            except Exception:
                linha_nova = 0
            continue

        if linha.startswith("---") or linha.startswith("+++"):
            continue

        if linha.startswith("-"):
            removidas_hunk += 1
            # Registra ponto de deleção na posição atual do novo arquivo
            linha_marca = max(1, linha_nova)
            if linha_marca not in mudancas:
                mudancas[linha_marca] = "deleted"

        elif linha.startswith("+"):
            if removidas_hunk > 0:
                # Substituição: essa linha nova corresponde a uma removida → modified
                mudancas[linha_nova] = "modified"
                removidas_hunk -= 1
            else:
                mudancas[linha_nova] = "added"
            linha_nova += 1

        else:
            # Linha de contexto: zera pendência de remoções e avança
            removidas_hunk = 0
            if linha_nova > 0:
                linha_nova += 1

    return mudancas

def parsear_hunks(diff: str) -> list:
    """Parseia unified diff e retorna lista de hunks para o popup de hover.

    Cada hunk (dict):
        "linhas":      list[int]  - linhas do novo arquivo afetadas
        "removidas":   list[str]  - texto das linhas removidas (sem prefixo -)
        "adicionadas": list[str]  - texto das linhas adicionadas (sem prefixo +)
        "cabecalho":   str        - linha @@ bruta do hunk
    """
    hunks:       list = []
    removidas:   list = []
    adicionadas: list = []
    linhas_hunk: list = []
    cabecalho_atual   = ''
    linha_nova        = 0
    linha_inicio_hunk = 1

    def _fechar():
        if removidas or adicionadas:
            hunks.append({
                "linhas":      list(linhas_hunk),
                "removidas":   list(removidas),
                "adicionadas": list(adicionadas),
                "cabecalho":   cabecalho_atual,
                "linha_inicio": linha_inicio_hunk,
            })

    for linha in diff.splitlines():
        if linha.startswith("@@"):
            _fechar()
            removidas.clear(); adicionadas.clear(); linhas_hunk.clear()
            cabecalho_atual = linha
            try:
                parte      = linha.split("+")[1].split(",")[0].split(" ")[0]
                linha_nova = int(parte)
            except Exception:
                linha_nova = 0
            linha_inicio_hunk = max(1, linha_nova)
            continue

        if linha.startswith(("---", "+++")):
            continue

        if linha.startswith("-"):
            removidas.append(linha[1:])
            linha_marca = max(1, linha_nova)
            if linha_marca not in linhas_hunk:
                linhas_hunk.append(linha_marca)
        elif linha.startswith("+"):
            adicionadas.append(linha[1:])
            if linha_nova > 0 and linha_nova not in linhas_hunk:
                linhas_hunk.append(linha_nova)
            linha_nova += 1
        else:
            if linha_nova > 0:
                linha_nova += 1

    _fechar()
    return hunks
