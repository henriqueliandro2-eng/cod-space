# 📁 LOG_/log.py
"""
Sistema de log centralizado da hen IDE.
Salva em arquivo e emite para o painel visual.

UM único arquivo:  hen.log
  → recebe tudo em ordem cronológica: ok / info / aviso / erro / excecao / crash
  → faulthandler (crash nativo C/Qt) aponta direto para ele via arquivo_direto
  → sys.excepthook (crash Python) usa log.crash()

Uso em qualquer arquivo do projeto:
    from LOG_.log import log
    log.info("git_ui.py", "_construir", "iniciando")
    log.ok("git_ui.py", "_construir", "ok")
    log.aviso("git_ui.py", "_construir", "atenção")
    log.erro("git_ui.py", "_construir", "falhou")
    log.crash("main.py", "excepthook", traceback_texto)

ARQUITETURA — FileHandler síncrono, sem thread:

  Python 3.14 + Windows: qualquer thread que bloqueie em Condition.wait()
  — com ou sem timeout — usa WaitForSingleObjectEx(bAlertable=TRUE).
  Qt/IAccessible (STA) entrega APCs COM via esse mecanismo. Resultado:
  0x8001010d em qualquer thread com fila, independente da implementação.

  Solução definitiva: sem thread de log. Sem fila. Sem nenhuma espera.

  logging.FileHandler (stdlib) é thread-safe via lock interno que usa
  EnterCriticalSection() — não-alertable, nunca recebe APCs COM.
  Gravação direta pelo thread chamador. Performance: microsegundos por linha,
  adequado para qualquer volume de log de IDE.

INICIALIZAÇÃO:
  log = _SistemaLog()   ← import-time: lê a preferência; só abre arquivo se ativa
  log.iniciar_worker()  ← no-op: mantido para compatibilidade com main.py

SHUTDOWN:
  app.aboutToQuit.connect(log.encerrar)
  encerrar() → fecha FileHandler limpo; cada sessão habilitada começa com
  hen.log truncado. Alternar durante a sessão preserva o conteúdo atual.
"""

import os
import json
import logging
import traceback
import threading
from datetime import datetime
from pathlib import Path

# ── Onde salvar o arquivo de log ──────────────────────────────────────
try:
    from CONFIGURA_ import (
        PASTA_LOGS as _PASTA_LOG,
        logs_arquivos_ativos as _ler_preferencia_logs,
    )
except Exception:
    _PASTA_LOG = None
    _ler_preferencia_logs = lambda: False

_PASTA_LOG = Path(_PASTA_LOG) if _PASTA_LOG else None
_ARQUIVO_LOG = _PASTA_LOG / "hen.log" if _PASTA_LOG else None


class _PassthroughFormatter(logging.Formatter):
    """Formatter pass-through: _SistemaLog já monta a linha completa.
    O logging não deve adicionar timestamp, nível ou nome próprio."""
    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


# ══════════════════════════════════════════════════════════════════════
class _SistemaLog:
    def __init__(self):
        self._estado_lock    = threading.RLock()
        self._callbacks_habilitacao = []
        self._logs_habilitados = bool(_ler_preferencia_logs())
        self._salvar_arquivo = False
        self._arq_direto     = None   # handle exclusivo do faulthandler (main.py)
        self._file_handler   = None   # FileHandler síncrono — vida inteira do processo

        # Logger stdlib nomeado; propagação desativada
        self._logger = logging.getLogger("hen")
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False

        if self._logs_habilitados:
            self._inicializar_arquivos(limpar=True)

    # ── Métodos públicos ──────────────────────────────────────────────

    def iniciar_worker(self):
        """No-op — mantido para compatibilidade com main.py.

        Python 3.14 + Windows: qualquer thread bloqueada em Condition.wait()
        — com ou sem timeout — usa WaitForSingleObjectEx(bAlertable=TRUE).
        Qt/IAccessible entrega APCs COM via wait alertable → 0x8001010d.
        Isso afeta _worker_disco manual (R9-04), QueueListener stdlib (R9-10)
        e qualquer outra fila/thread de espera. Não há implementação de
        thread segura nesse ambiente.

        Solução definitiva: FileHandler síncrono puro, sem thread.
        O lock interno do FileHandler usa EnterCriticalSection() — não-alertable.
        Performance: microsegundos por linha; adequado para volume de log de IDE.
        """
        pass   # intencional

    def flush_forcado(self):
        """Force fsync ao disco — apenas para pontos DIAG críticos.  # DIAG-TEMP
        logging.FileHandler.emit() já chama flush() (buffer Python→OS),
        mas abort() via qFatal não faz fsync. Este método garante que os
        dados cheguem ao disco mesmo se o processo morrer logo em seguida."""  # DIAG-TEMP
        try:  # DIAG-TEMP
            if self._file_handler and hasattr(self._file_handler, 'stream') \
                    and self._file_handler.stream:  # DIAG-TEMP
                self._file_handler.flush()  # DIAG-TEMP
                os.fsync(self._file_handler.stream.fileno())  # DIAG-TEMP
        except Exception:  # DIAG-TEMP
            pass  # DIAG-TEMP

    def encerrar(self):
        """Desativa os destinos e fecha os arquivos no encerramento da IDE."""
        self.configurar_arquivos_ativos(False)

    @property
    def habilitado(self) -> bool:
        return self._logs_habilitados

    def registrar_callback_habilitacao(self, callback) -> None:
        """Registra um destino extra (faulthandler/streams/workers) para o toggle."""
        with self._estado_lock:
            if callback not in self._callbacks_habilitacao:
                self._callbacks_habilitacao.append(callback)
            ativo = self._logs_habilitados
        try:
            callback(ativo)
        except Exception:
            pass

    def configurar_arquivos_ativos(self, ativo: bool) -> None:
        """Liga/desliga gravação e todos os destinos internos sem apagar logs antigos."""
        if not isinstance(ativo, bool):
            ativo = True

        with self._estado_lock:
            if self._logs_habilitados == ativo:
                return

            if ativo:
                # Em reativação durante a sessão, acrescenta ao arquivo existente;
                # não apaga histórico como faz a inicialização de um novo processo.
                self._inicializar_arquivos(limpar=False)
                self._logs_habilitados = True
                callbacks = tuple(self._callbacks_habilitacao)
                for callback in callbacks:
                    try:
                        callback(True)
                    except Exception:
                        pass
                return

            # Bloqueia novas chamadas antes de desligar destinos e fechar handles.
            self._logs_habilitados = False
            callbacks = tuple(self._callbacks_habilitacao)
            for callback in callbacks:
                try:
                    callback(False)
                except Exception:
                    pass
            self._fechar_arquivos()

    def info(self, arquivo: str, metodo: str, mensagem: str, dado=None):
        self._registrar("INFO", arquivo, metodo, mensagem, dado)

    def debug(self, arquivo: str, metodo: str, mensagem: str, dado=None):
        self._registrar("DEBUG", arquivo, metodo, mensagem, dado)

    def ok(self, arquivo: str, metodo: str, mensagem: str, dado=None):
        self._registrar("OK", arquivo, metodo, mensagem, dado)

    def aviso(self, arquivo: str, metodo: str, mensagem: str, dado=None):
        self._registrar("AVISO", arquivo, metodo, mensagem, dado)

    def erro(self, arquivo: str, metodo: str, mensagem: str, dado=None):
        self._registrar("ERRO", arquivo, metodo, mensagem, dado)

    def excecao(self, arquivo: str, metodo: str, mensagem: str):
        tb = traceback.format_exc()
        self._registrar("EXCEC", arquivo, metodo, mensagem, tb)

    def crash(self, arquivo: str, metodo: str, texto: str):
        """Crash Python não tratado — sys.excepthook. Escrita direta, sem fila."""
        self._escrever_secao_direta("CRASH", f"[{arquivo}.{metodo}]", texto)

    def fault(self, texto: str):
        """Dump manual de faulthandler. Escrita direta, sem fila."""
        self._escrever_secao_direta("FAULTHANDLER", "", texto)

    def caminho_arquivo(self) -> str:
        return str(_ARQUIVO_LOG) if _ARQUIVO_LOG else ""

    @property
    def arquivo_direto(self):
        """Handle aberto — passado a faulthandler.enable() em main.py."""
        return self._arq_direto

    # ── Interno ───────────────────────────────────────────────────────

    def _registrar(self, nivel: str, arquivo: str, metodo: str, mensagem: str, dado=None):
        with self._estado_lock:
            # Retorno antes de timestamp, serialização, formatação, disco e sinal Qt.
            if not self._logs_habilitados:
                return

            agora    = datetime.now().strftime("%H:%M:%S")
            dado_str = self._formatar_dado(dado)
            local    = f"{arquivo} › {metodo}"

            # ── Arquivo — gravação síncrona pelo thread chamador ───────
            # FileHandler.emit() usa o lock interno do logging.
            if self._salvar_arquivo:
                linha = (
                    f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} "
                    f"[{nivel}] {local} — {mensagem}"
                    + (f" | {dado_str}" if dado_str else "")
                )
                self._logger.info(linha)

            # ── Painel visual (log_signal) — só AVISO/ERRO/OK/EXCEC ────
            try:
                from CONFIGURA_ import MODO_PRODUCAO as _modo_prod
            except Exception:
                _modo_prod = False
            _niveis_signal = {"ERRO", "EXCEC"} if _modo_prod else {"AVISO", "ERRO", "OK", "EXCEC"}
            if nivel in _niveis_signal:
                texto_visual = f"{agora}  {local} — {mensagem}"
                if dado_str:
                    texto_visual += f"  |  {dado_str}"
                try:
                    from LOG_.log_signal import log_signal
                    log_signal.nova_entrada.emit(nivel.strip(), texto_visual)
                except Exception:
                    pass  # Qt ainda não iniciou — ignora silenciosamente

    @staticmethod
    def _formatar_dado(dado) -> str:
        if dado is None:
            return ""
        if isinstance(dado, (dict, list)):
            try:
                return json.dumps(dado, ensure_ascii=False, default=str)
            except Exception:
                return str(dado)
        return str(dado)

    def _rotacionar_na_inicializacao(self):
        """Compatibilidade: a sessão já limpa o arquivo ao inicializar."""
        return None

    def _abrir_direto(self):
        """Abre handle exclusivo para faulthandler.enable() em main.py.
        Este handle nunca é usado para gravação normal de logs."""
        if _ARQUIVO_LOG is None:
            self._arq_direto = None
            return
        try:
            self._arq_direto = open(_ARQUIVO_LOG, "a", encoding="utf-8", buffering=1)
        except Exception:
            self._arq_direto = None

    def _configurar_file_handler(self):
        """FileHandler síncrono — ativo da inicialização ao encerramento.
        Nenhuma thread. Nenhuma fila. Lock interno: EnterCriticalSection (não-alertable)."""
        if _ARQUIVO_LOG is None:
            self._salvar_arquivo = False
            return
        try:
            self._file_handler = logging.FileHandler(
                filename=str(_ARQUIVO_LOG),
                mode="a",
                encoding="utf-8",
                delay=False,
            )
            self._file_handler.setFormatter(_PassthroughFormatter())
            self._file_handler.setLevel(logging.DEBUG)
            self._logger.addHandler(self._file_handler)
            self._salvar_arquivo = True
        except Exception:
            self._salvar_arquivo = False

    def _inicializar_arquivos(self, limpar: bool) -> None:
        """Abre destinos somente quando logs estão habilitados."""
        self._salvar_arquivo = False
        if _PASTA_LOG is None or _ARQUIVO_LOG is None:
            return
        try:
            _PASTA_LOG.mkdir(parents=True, exist_ok=True)
            if limpar:
                with open(_ARQUIVO_LOG, "w", encoding="utf-8"):
                    pass
            self._abrir_direto()
            self._escrever_cabecalho_sessao()
            self._configurar_file_handler()
        except Exception:
            self._salvar_arquivo = False
            self._fechar_arquivos()

    def _fechar_arquivos(self) -> None:
        """Fecha handles próprios sem remover nem truncar os arquivos existentes."""
        if self._file_handler:
            try:
                self._logger.removeHandler(self._file_handler)
                self._file_handler.flush()
                self._file_handler.close()
            except Exception:
                pass
            self._file_handler = None
        self._salvar_arquivo = False
        if self._arq_direto:
            try:
                self._arq_direto.flush()
                self._arq_direto.close()
            except Exception:
                pass
            self._arq_direto = None

    def _escrever_cabecalho_sessao(self):
        """Cabeçalho de sessão — escrito uma vez na abertura, antes do FileHandler."""
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(_ARQUIVO_LOG, "a", encoding="utf-8", buffering=1) as f:
                f.write(f"{'═' * 60}\n")
                f.write(f"  SESSÃO INICIADA: {agora}\n")
                f.write(f"{'═' * 60}\n")
                f.write(f"  FAULTHANDLER ATIVO\n")
                f.write(f"{'─' * 60}\n")
        except Exception:
            pass

    def _escrever_secao_direta(self, titulo: str, contexto: str, texto: str):
        """Escrita direta no arquivo — usada apenas por crash() e fault().
        Não passa pelo FileHandler; garante gravação mesmo em shutdown."""
        with self._estado_lock:
            if not self._logs_habilitados:
                return
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            bloco = (
                f"\n[{ts}] {'═' * 20} {titulo} {'═' * 20}\n"
                + (f"[{ts}] {contexto}\n" if contexto else "")
                + texto.strip() + "\n"
                + f"{'─' * 60}\n"
            )
            try:
                with open(_ARQUIVO_LOG, "a", encoding="utf-8", buffering=1) as f:
                    f.write(bloco)
            except Exception:
                pass


# ── Instância global ──────────────────────────────────────────────────
log = _SistemaLog()
