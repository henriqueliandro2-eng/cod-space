# main.py
"""

Ponto de entrada da IDE hen-basic-ide.
Execute este arquivo para iniciar o editor.

Ordem relevante do boot:
  1. O worker de autocomplete sai antes das rotas de log da IDE.
  2. O AppData migra arquivos legados antes da primeira abertura dos logs.
  3. A preferência logs.arquivos_ativos é lida antes do redirecionamento.
  4. Streams ausentes vão para hen.log quando ativo e os.devnull quando off.
  5. _log_boot importa o logger antes de QApplication; off não abre arquivo.
  6. O picker adquire QLockFile; depois, o diagnóstico de workers lê a mesma
     preferência e evita abrir hen_workers.log quando desligada.
  7. Um callback sincroniza logger, workers, streams e faulthandler em mudanças.
  8. Fontes, licença e janela seguem a inicialização normal.

Observação: _log_boot ainda acontece antes do lock do picker; essa ordem legada
foi mantida. Com a opção desligada, a importação do logger não cria o arquivo.
"""
#al; meus importe mais importante: 🚀
import os
import sys
from COMPARTILHADO_.processos.streams_seguras import (
    garantir_streams_seguros,
    habilitar_faulthandler_seguro,
)

_WORKER_AUTOCOMPLETE = "--hen-autocomplete-worker" in sys.argv
_STREAMS_AUSENTES = garantir_streams_seguros(
    sys, worker_com_pipes=_WORKER_AUTOCOMPLETE
)

from CONFIGURA_ import TEMA_QT_PADRAO, IMAGEM_ICO, logs_arquivos_ativos


def _capturar_perfil_motores_cli() -> None:
    """Preserva o perfil CLI antes de QApplication processar seus argumentos."""
    argumentos = sys.argv[1:]
    for indice, argumento in enumerate(argumentos):
        if argumento.startswith("--perfil-motores="):
            perfil = argumento.split("=", 1)[1].strip()
            if not perfil:
                raise ValueError("--perfil-motores precisa de um nome de perfil.")
            os.environ["HEN_PERFIL_MOTORES"] = perfil
            del sys.argv[indice + 1]
            return
        if argumento == "--perfil-motores":
            if indice + 1 >= len(argumentos):
                raise ValueError("--perfil-motores precisa de um nome de perfil.")
            perfil = argumentos[indice + 1].strip()
            if not perfil:
                raise ValueError("--perfil-motores precisa de um nome de perfil.")
            os.environ["HEN_PERFIL_MOTORES"] = perfil
            del sys.argv[indice + 1:indice + 3]
            return


_capturar_perfil_motores_cli()


def _capturar_motores_ativos_cli() -> tuple[str, ...] | None:
    """Remove a seleção visual dos argumentos antes de QApplication."""
    for indice, argumento in enumerate(sys.argv[1:], start=1):
        if argumento.startswith("--motores-ativos="):
            valor = argumento.split("=", 1)[1]
            del sys.argv[indice]
            return tuple(nome.strip() for nome in valor.split(",") if nome.strip())
        if argumento == "--motores-ativos":
            if indice + 1 >= len(sys.argv):
                raise ValueError("--motores-ativos precisa de uma lista de motores.")
            valor = sys.argv[indice + 1]
            del sys.argv[indice:indice + 2]
            return tuple(nome.strip() for nome in valor.split(",") if nome.strip())
    return None


_MOTORES_ATIVOS_CLI = _capturar_motores_ativos_cli()


# ── Worker de autocomplete no .exe: intercepta ANTES de qualquer import Qt ────
if _WORKER_AUTOCOMPLETE:
    from _MOTORES_.EDITORES.Autocomplete.autocomplete_worker import main as _worker_main
    _worker_main()
    sys.exit(0)

from COMPARTILHADO_.APPDATA import appdata
appdata.inicializar()

# Leia a preferência antes de qualquer redirecionamento de stream. Em modo GUI,
# stdout/stderr podem ser None; quando logs estão desligados, use os.devnull em
# vez de criar hen.log. O handle real é conectado depois que o logger inicializa.
_LOGS_ATIVOS_BOOT = logs_arquivos_ativos()
_STREAM_NULO = None


def _ajustar_streams_log(logger, ativo: bool) -> None:
    """Redireciona apenas streams que já eram ausentes no boot."""
    global _STREAM_NULO
    if not any(_STREAMS_AUSENTES):
        return

    destino = getattr(logger, "arquivo_direto", None) if ativo else None
    if destino is None:
        if _STREAM_NULO is None or _STREAM_NULO.closed:
            _STREAM_NULO = open(
                os.devnull, "w", encoding="utf-8", buffering=1
            )
        destino = _STREAM_NULO

    if _STREAMS_AUSENTES[0]:
        sys.stdout = destino
    if _STREAMS_AUSENTES[1]:
        sys.stderr = destino


if any(_STREAMS_AUSENTES):
    _log_boot_early = None
    if _LOGS_ATIVOS_BOOT:
        try:
            from LOG_.log import log as log_boot_early
        except Exception:
            log_boot_early = None
    _ajustar_streams_log(_log_boot_early, _LOGS_ATIVOS_BOOT)

import tempfile
import signal
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QLockFile, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QIcon
from CONFIGURA_.fontes import carregar_fontes

# ── Mensagens internas do Qt → log ────────────────────────────────────────────
def _qt_message_handler(mode, context, message):
    from LOG_.log import log
    texto = message.strip()
    if not texto:
        return
    try:
        from LOG_.traducao_legivel import incluir_traducao_legivel
        texto = incluir_traducao_legivel(texto, "LOG_/Qt")
    except Exception:
        # O handler do Qt não deve perder a mensagem técnica original.
        pass
    if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
        (getattr(log, "erro", None) or log.aviso)("main.py", "_qt_message_handler", texto)
    else:
        log.info("main.py", "_qt_message_handler", texto)

def _caminho_recurso(relativo: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relativo)

def _instalar_veh_com():
    """Instala VEH que filtra 0x8001010d antes do faulthandler (R9-12).

    0x8001010D = RPC_E_CANTCALLOUT_ININPUTSYNCCALL.
    O Qt/Windows gera essa exceção internamente (IAccessible, shell, WMF) e
    JÁ a trata — o APP não crasha. O faulthandler interceptava antes do Qt e
    imprimia "Windows fatal exception" como falso alarme.
    Retornamos EXCEPTION_CONTINUE_EXECUTION para devolver ao Qt.
    No-op em plataformas não-Windows.
    """
    if sys.platform != "win32":
        return None
    import ctypes
    _PVECTORED = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)

    @_PVECTORED
    def _handler(exc_pointers):
        try:
            # exc_pointers → EXCEPTION_POINTERS* → ExceptionRecord* → ExceptionCode
            exc_rec = ctypes.c_void_p.from_address(exc_pointers).value
            code    = ctypes.c_uint.from_address(exc_rec    ).value
            flags   = ctypes.c_uint.from_address(exc_rec + 4).value
            # 0x8001010D continuável (flags & 1 == 0) → devolver ao Qt
            if code == 0x8001010D and not (flags & 0x1):
                return -1  # EXCEPTION_CONTINUE_EXECUTION
        except Exception:
            pass
        return 0  # EXCEPTION_CONTINUE_SEARCH

    ctypes.windll.kernel32.AddVectoredExceptionHandler(1, _handler)
    return _handler  # referência mantida pelo chamador — evita GC do callback

# Handle do VEH mantido em módulo para evitar GC do callback
_veh_handle = None

def main():
    import traceback

    # Diagnóstico do roteamento deve existir antes de qualquer decisão do boot.
    # O logger completo é inicializado mais abaixo; esta função mantém o
    # diagnóstico disponível mesmo quando o processo falha durante o startup.
    def _log_boot(msg: str) -> None:
        try:
            from LOG_.log import log as _boot_log
            _boot_log.info("main.py", "main", msg)
        except Exception:
            try:
                print(msg, flush=True)
            except Exception:
                pass

    _log_boot(f"sys.argv recebido: {sys.argv!r}")
    APP = QApplication(sys.argv)

    # ── Parseia --projeto=<caminho> ANTES do lock ─────────────────────────────
    # Instâncias com --projeto são janelas de editor independentes — múltiplas
    # são desejadas (uma por projeto). Só o picker (sem --projeto) é singular.
    _projeto_arg: str | None = None
    for _a in sys.argv[1:]:
        if _a.startswith("--projeto="):
            _projeto_arg = _a[len("--projeto="):]
            break

    if _projeto_arg:
        _log_boot(f"ROTA: MainWindow direto com projeto={_projeto_arg}")
        _log_boot("═" * 70)
        _log_boot(f">>> INÍCIO DA JANELA DO PROJETO: {_projeto_arg} <<<")
        _log_boot("═" * 70)
        _log_boot("\n")
    else:
        _log_boot("ROTA: JanelaPicker boot")
        _log_boot("═" * 70)
        _log_boot(">>> INÍCIO DA TELA DE BOAS-VINDAS (PICKER) <<<")
        _log_boot("═" * 70)
        _log_boot("\n")

    # Adquire o lock apenas para o picker (modo boot sem --projeto).
    # _log_boot já importou o logger antes deste ponto. Com logs desligados,
    # essa importação não abre arquivos; com logs ativos, a ordem legada ainda
    # permite que uma segunda instância toque o log antes de ser rejeitada.
    _lock: QLockFile | None = None
    if _projeto_arg is None:
        _lock_name = "hen_ide_picker.lock" if getattr(sys, "frozen", False) else "hen_ide_picker_dev.lock"
        _lock = QLockFile(os.path.join(tempfile.gettempdir(), _lock_name))
        _lock.setStaleLockTime(0)
        if not _lock.tryLock(100):
            sys.exit(0)

    # Abre/trunca o diagnóstico em toda inicialização, inclusive quando o
    # picker não dispara nenhum worker instrumentado durante o boot.
    from COMPARTILHADO_.THREAD import diagnostico_workers as _worker_diagnostics

    from LOG_.log import log
    qInstallMessageHandler(_qt_message_handler)

    # ── Confirma modo de log síncrono (R9-11) ────────────────────────────────
    # log.iniciar_worker() é no-op desde R9-11: o sistema usa FileHandler
    # síncrono com EnterCriticalSection (lock não-alertable), sem thread de
    # fila. Chamada mantida para compatibilidade de interface — não cria
    # nenhuma thread interna. Não há mais QueueHandler / QueueListener.
    log.iniciar_worker()

    # ── Faulthandler APÓS QApplication() ─────────────────────────────────────
    import faulthandler
    global _veh_handle

    def _configurar_destinos_log(ativo: bool) -> None:
        """Mantém todos os destinos diretos sincronizados com a preferência."""
        _ajustar_streams_log(log, ativo)
        try:
            _worker_diagnostics.configurar_arquivos_ativos(ativo)
        except Exception:
            pass

        if not ativo:
            try:
                faulthandler.disable()
            except Exception:
                pass
            if os.name != "nt" and hasattr(signal, "SIGTERM"):
                try:
                    faulthandler.unregister(signal.SIGTERM)
                except Exception:
                    pass
            return

        handle = log.arquivo_direto
        if handle is None:
            return
        habilitar_faulthandler_seguro(faulthandler, handle)
        if os.name != "nt" and hasattr(signal, "SIGTERM"):
            try:
                faulthandler.unregister(signal.SIGTERM)
            except Exception:
                pass
            try:
                faulthandler.register(
                    signal.SIGTERM, file=handle, all_threads=True
                )
            except Exception:
                pass

    log.registrar_callback_habilitacao(_configurar_destinos_log)
    APP.aboutToQuit.connect(log.encerrar)

    # ── VEH: silencia 0x8001010d antes do faulthandler (R9-12) ───────────────
    # (instalação já feita acima, antes do faulthandler.enable)

    # ── sys.excepthook: exceções Python não tratadas → hen.log ───────────────
    def excepthook(exc_type, exc_value, exc_tb):
        texto = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            from LOG_.traducao_legivel import incluir_traducao_legivel
            texto_log = incluir_traducao_legivel(texto, "LOG_/crash")
            log.crash("main.py", "excepthook", texto_log)
        except Exception:
            try:
                log.crash("main.py", "excepthook", texto)
            except Exception:
                pass
        if log.habilitado:
            try:
                traceback.print_exception(exc_type, exc_value, exc_tb)
            except Exception:
                pass
        sys.exit(1)

    sys.excepthook = excepthook

    APP.setStyle(TEMA_QT_PADRAO)
    APP.setWindowIcon(QIcon(IMAGEM_ICO))

    def _registrar_main_window(janela):
        from _NUCLEO_.APP.window_registry import registrar_janela

        registrar_janela(APP, janela)
        return janela

    nomes = carregar_fontes()
    log.ok("main.py", "[hen] Fontes carregadas:", nomes)

    # _projeto_arg já foi parseado antes do lock (ver acima)
    projeto_inicial = _projeto_arg

    # ── 🔑 Validação de Licença ────────────────────────────────────────────────
    from CONFIGURA_.gerenciador_licenca import verificar_licenca_local

    if not verificar_licenca_local():
        log.aviso("main.py", "validar_licenca", "Licença não encontrada ou inválida. Abrindo tela de ativação.")
        from _NUCLEO_.APP.janela_primeiro_acesso import JanelaPrimeiroAcesso

        tela_ativacao = JanelaPrimeiroAcesso()
        if tela_ativacao.exec() != JanelaPrimeiroAcesso.Accepted:
            log.aviso("main.py", "validar_licenca", "Configuração inicial cancelada. Encerrando IDE.")
            sys.exit(0)

        log.ok("main.py", "validar_licenca", "Licença ativada com sucesso pelo usuário!")

    if projeto_inicial:
        # ── Modo editor: abre direto no projeto solicitado ────────────────────
        log.info("main.py", "main", f"abrindo projeto: {projeto_inicial}")
        try:
            from _NUCLEO_.APP.Main_window import MainWindow
            janela = _registrar_main_window(
                MainWindow(
                    projeto_inicial=projeto_inicial,
                    motores_ativos=_MOTORES_ATIVOS_CLI,
                )
            )
            log.info(
                "main.py",
                "main",
                f"MainWindow criada: projeto={projeto_inicial}",
            )
            from _NUCLEO_.APP.window_geometry import exibir_janela_adaptativa
            exibir_janela_adaptativa(janela)
            log.info(
                "main.py",
                "main",
                f"MainWindow.show() chamado: projeto={projeto_inicial}",
            )
        except Exception as exc:
            log.erro(
                "main.py",
                "main",
                f"exceção ao criar/mostrar MainWindow: {exc!r}",
            )
            raise
    else:
        # ── Modo picker: tela leve de boas-vindas (sem threads pesadas) ───────
        log.info("main.py", "main", "modo boot — exibindo JanelaPicker")
        from _NUCLEO_.APP.Boas_Vindas.janela_picker import JanelaPicker
        janela = JanelaPicker(modo="boot")
        log.info("main.py", "main", "JanelaPicker criada: modo=boot")

        def _abrir_projeto_no_mesmo_processo(caminho: str) -> None:
            """Troca o picker inicial pela MainWindow sem relançar a IDE.

            O relançamento é reservado para abrir um projeto em uma janela
            independente. No boot, manter o mesmo QApplication evita que o
            processo que iniciou a tela de boas-vindas termine antes de a
            janela do projeto existir.
            """
            nonlocal janela
            picker = janela
            log.info("main.py", "main", "\n")
            log.info(
                "main.py",
                "main",
                f"picker concluiu seleção; abrindo no mesmo processo: {caminho}",
            )
            try:
                picker._salvar_config()
            except (AttributeError, RuntimeError) as exc:
                log.erro(
                    "main.py",
                    "_abrir_projeto_no_mesmo_processo",
                    f"exceção ao salvar configuração do picker: {exc!r}",
                )
                pass
            overlay = picker._obter_overlay_transicao(
                "Inicializando núcleo e motores..."
            )
            try:
                from PySide6.QtCore import QEventLoop
                from _NUCLEO_.APP.transicao_workspace import (
                    transicionar_picker_para_mainwindow,
                )

                def _construir_main():
                    nonlocal janela
                    from _NUCLEO_.APP.Main_window import MainWindow

                    def _ao_progredir(mensagem: str) -> None:
                        overlay.set_mensagem(mensagem)
                        overlay.repaint()

                    janela = _registrar_main_window(
                        MainWindow(
                            projeto_inicial=caminho,
                            motores_ativos=picker.motores_selecionados(),
                            loading_overlay=overlay,
                            ao_progredir=_ao_progredir,
                        )
                    )
                    log.info(
                        "main.py",
                        "_abrir_projeto_no_mesmo_processo",
                        f"MainWindow criada: projeto={caminho}",
                    )
                    return janela

                def _exibir_main(main_window):
                    main_window.showMaximized()
                    overlay.vincular_janela(main_window)
                    overlay.raise_()
                    overlay.repaint()
                    # Hide the picker before the queued _iniciar_interface
                    # opens the project and starts session restoration.
                    picker.hide()
                    log.info(
                        "main.py",
                        "_abrir_projeto_no_mesmo_processo",
                        f"MainWindow exibida: projeto={caminho}",
                    )

                def _fechar_picker():
                    picker._preservar_overlay_transicao = True
                    picker._motivo_fechamento = (
                        "transição para MainWindow no mesmo processo"
                    )
                    log.info(
                        "main.py",
                        "_abrir_projeto_no_mesmo_processo",
                        f"fechando picker após MainWindow exibida: {caminho}",
                    )
                    picker.close()

                transicionar_picker_para_mainwindow(
                    overlay=overlay,
                    construir_main=_construir_main,
                    exibir_main=_exibir_main,
                    fechar_picker=_fechar_picker,
                    processar_eventos=lambda: QApplication.processEvents(
                        QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
                    ),
                )
            except Exception as exc:
                log.erro(
                    "main.py",
                    "_abrir_projeto_no_mesmo_processo",
                    f"exceção ao criar/mostrar MainWindow: {exc!r}",
                )
                raise

            log.info("main.py", "_abrir_projeto_no_mesmo_processo", "\n")

        janela.projeto_escolhido.connect(_abrir_projeto_no_mesmo_processo)
        # Mantém uma referência explícita durante todo o loop de eventos.
        # O picker também usa WA_DeleteOnClose para ser destruído no close.
        from _NUCLEO_.APP.window_geometry import exibir_janela_adaptativa
        exibir_janela_adaptativa(janela)
        log.info("main.py", "main", "JanelaPicker.show() chamado: modo=boot")

    sys.exit(APP.exec())

if __name__ == "__main__":
    import traceback
    try:
        main()
    except Exception:
        texto = traceback.format_exc()
        try:
            from LOG_.log import log
            from LOG_.traducao_legivel import incluir_traducao_legivel
            log.crash(
                "main.py",
                "__main__",
                incluir_traducao_legivel(texto, "LOG_/crash"),
            )
        except Exception:
            try:
                from LOG_.log import log
                log.crash("main.py", "__main__", texto)
            except Exception:
                pass
        sys.exit(1)
