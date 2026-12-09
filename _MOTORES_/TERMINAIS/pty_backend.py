"""Backend de pseudo-terminal para sessões interativas."""

from __future__ import annotations

import codecs
import errno
import importlib.util
import logging
import os
import platform
import queue
import signal
import shutil
import subprocess
import sys
import threading
import time
from COMPARTILHADO_.processos.processo_sem_console import opcoes_processo_sem_console


def codificar_linha_comando(comando, *, tty: bool) -> bytes:
    """Encode one submitted line using the terminator expected by its backend."""
    terminador = b"\r" if tty else b"\n"
    return str(comando).encode("utf-8") + terminador


def codificar_tecla_pty(
    tecla: str,
    texto: str = "",
    *,
    windows: bool = False,
    control: bool = False,
) -> bytes | None:
    """Map common Qt key names to terminal input bytes without local echo."""
    sequencias = {
        "enter": b"\r",
        "backspace": b"\x08" if windows else b"\x7f",
        "delete": b"\x1b[3~",
        "up": b"\x1b[A",
        "down": b"\x1b[B",
        "right": b"\x1b[C",
        "left": b"\x1b[D",
        "home": b"\x1b[H",
        "end": b"\x1b[F",
        "page_up": b"\x1b[5~",
        "page_down": b"\x1b[6~",
        "tab": b"\t",
        "escape": b"\x1b",
    }
    if tecla in sequencias:
        return sequencias[tecla]
    if control and texto:
        if len(texto) == 1 and ord(texto) < 32:
            return texto.encode("utf-8")
        letra = texto[-1].lower()
        if "a" <= letra <= "z":
            return bytes((ord(letra) - ord("a") + 1,))
        return None
    if texto and all(caractere.isprintable() for caractere in texto):
        return texto.encode("utf-8")
    return None


class TerminalOutputParser:
    """Turn terminal redraw controls into text and cursor-edit operations."""

    def __init__(self):
        self._pending = ""
        self._pending_cr = False

    def reset(self) -> None:
        self._pending = ""
        self._pending_cr = False

    def feed(self, text: str) -> list[tuple[str, object]]:
        dados = self._pending + str(text or "")
        self._pending = ""
        eventos: list[tuple[str, object]] = []
        trecho: list[str] = []

        def descarregar_trecho():
            if trecho:
                eventos.append(("text", "".join(trecho)))
                trecho.clear()

        indice = 0
        if self._pending_cr:
            self._pending_cr = False
            if dados.startswith("\n"):
                eventos.append(("newline", None))
                indice = 1
            else:
                eventos.append(("carriage_return", None))

        while indice < len(dados):
            caractere = dados[indice]
            if caractere == "\r":
                descarregar_trecho()
                if indice + 1 == len(dados):
                    self._pending_cr = True
                    indice += 1
                elif dados[indice + 1] == "\n":
                    eventos.append(("newline", None))
                    indice += 2
                else:
                    eventos.append(("carriage_return", None))
                    indice += 1
                continue
            if caractere == "\n":
                descarregar_trecho()
                eventos.append(("newline", None))
                indice += 1
                continue
            if caractere != "\x1b":
                if caractere == "\t" or caractere >= " ":
                    trecho.append(caractere)
                indice += 1
                continue

            if indice + 1 >= len(dados):
                self._pending = dados[indice:]
                break

            tipo_sequencia = dados[indice + 1]
            if tipo_sequencia == "[":
                fim = indice + 2
                while fim < len(dados) and not ("@" <= dados[fim] <= "~"):
                    fim += 1
                if fim >= len(dados):
                    self._pending = dados[indice:]
                    break

                parametros = dados[indice + 2:fim]
                final = dados[fim]
                sequencia = dados[indice:fim + 1]
                if final == "m":
                    # Retain SGR for the widget's existing color formatter.
                    trecho.append(sequencia)
                elif final == "G":
                    descarregar_trecho()
                    try:
                        coluna = int(parametros.split(";")[-1] or "1")
                    except ValueError:
                        coluna = 1
                    eventos.append(("move_column", max(0, coluna - 1)))
                elif final == "K":
                    descarregar_trecho()
                    try:
                        modo = int(parametros or "0")
                    except ValueError:
                        modo = 0
                    eventos.append(("clear_line", modo))
                elif final in {"D", "C"}:
                    descarregar_trecho()
                    try:
                        quantidade = int(parametros or "1")
                    except ValueError:
                        quantidade = 1
                    eventos.append(
                        ("move_column_delta", -quantidade if final == "D" else quantidade)
                    )
                # Other CSI controls (including cursor visibility) are not text.
                indice = fim + 1
                continue

            if tipo_sequencia == "]":
                bel = dados.find("\x07", indice + 2)
                st = dados.find("\x1b\\", indice + 2)
                fins = ([bel + 1] if bel >= 0 else []) + (
                    [st + 2] if st >= 0 else []
                )
                if not fins:
                    self._pending = dados[indice:]
                    break
                indice = min(fins)
                continue

            # Ignore other two-byte ESC controls.
            indice += 2

        descarregar_trecho()
        return eventos


def novo_decodificador_utf8():
    """Cria um decodificador que preserva caracteres divididos entre leituras."""
    return codecs.getincrementaldecoder("utf-8")(errors="replace")


def tratar_ctrl_c(has_selection, copiar, interromper):
    """Ctrl+C copia a seleção; sem seleção, interrompe o processo do terminal."""
    if has_selection:
        copiar()
        return "copiado"
    interromper()
    return "interrompido"


class PtyBackend:
    """Adapta ConPTY/WinPTY, PTY POSIX e o fallback QProcess."""

    def __init__(
        self,
        parent=None,
        *,
        system=None,
        qprocess_factory=None,
        warning_callback=None,
    ):
        self.parent = parent
        self.system = system or platform.system()
        self._qprocess_factory = qprocess_factory
        self._warning_callback = warning_callback
        self._mode = "not_started"
        self.process = None
        self._winpty = None
        self._master_fd = None
        self._session_id = None
        self._reader_queue = queue.Queue(maxsize=256)
        self._reader_stop = threading.Event()
        self._reader_thread = None
        self._reader_output_received = threading.Event()
        self._winpty_failure_lock = threading.Lock()
        self._fallback_lock = threading.Lock()
        self._fallback_in_progress = False
        self.winpty_morreu_sem_saida = False
        self.winpty_motivo_falha = None
        self._command = None
        self._cwd = None
        self._env = {}
        self.resolved_command = None
        self.pid = None
        self.winpty_agent_path = None
        self.fallback_reason = None
        self._closed = False
        self._dll_directory_handles = []

    @property
    def mode(self):
        return self._mode

    def is_tty(self) -> bool:
        return self._mode in {"posix_pty", "winpty"}

    def iniciar(self, program, args=None, *, cwd=None, env=None):
        args = list(args or [])
        self._command = [str(program), *map(str, args)]
        env = dict(env or os.environ)
        self._cwd = cwd
        self._env = env
        self._reader_output_received.clear()
        self._reader_stop.clear()
        with self._winpty_failure_lock:
            self.winpty_morreu_sem_saida = False
            self.winpty_motivo_falha = None
        self.resolved_command = self._command[0]

        if self.system == "Windows":
            self._garantir_variaveis_windows(env)
            try:
                self._iniciar_winpty(cwd=cwd, env=env)
            except ImportError as exc:
                motivo = f"pywinpty não está disponível: {exc}"
            except Exception as exc:
                motivo = f"não foi possível iniciar pywinpty: {exc}"
                self._descartar_winpty_parcial()
            else:
                time.sleep(0.12)
                if self._winpty_ativo():
                    return self
                motivo = "Processo WinPTY encerrou logo após spawn"
                self._descartar_winpty_parcial()

            self._iniciar_qprocess(cwd=cwd, env=env)
            self._avisar_fallback(motivo)
            return self

        if os.name == "posix":
            self._iniciar_posix(cwd=cwd, env=env)
            return self

        self._iniciar_qprocess(cwd=cwd, env=env)
        self._avisar_fallback("PTY nativo indisponível neste sistema")
        return self

    def _iniciar_posix(self, *, cwd, env):
        import pty

        master_fd, slave_fd = pty.openpty()

        def adquirir_terminal_controlador():
            try:
                import fcntl
                import termios

                ioctl = getattr(termios, "TIOCSCTTY", None)
                if ioctl is not None:
                    fcntl.ioctl(0, ioctl, 0)
            except (ImportError, OSError):
                # isatty() continua disponível mesmo em plataformas sem TIOCSCTTY.
                pass

        try:
            self.process = subprocess.Popen(
                self._command,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=cwd,
                env=env,
                close_fds=True,
                start_new_session=True,
                preexec_fn=adquirir_terminal_controlador,
            )
        except Exception:
            os.close(master_fd)
            os.close(slave_fd)
            raise

        os.close(slave_fd)
        os.set_blocking(master_fd, False)
        self._master_fd = master_fd
        self._session_id = self.process.pid
        self.pid = self.process.pid
        self._mode = "posix_pty"

    def _iniciar_winpty(self, *, cwd, env):
        self._preparar_caminhos_winpty(env)
        from winpty import PtyProcess

        kwargs = {
            "cwd": cwd,
            "env": env,
            "dimensions": (30, 100),
        }
        try:
            self._winpty = PtyProcess.spawn(
                self._command, codec="utf-8", **kwargs
            )
        except TypeError:
            # Compatibilidade com versões do pywinpty sem o argumento codec.
            self._winpty = PtyProcess.spawn(self._command, **kwargs)
        self.process = self._winpty
        self._mode = "winpty"
        self.pid = self._obter_pid()
        self._reader_thread = threading.Thread(
            target=self._ler_winpty,
            name="hen-terminal-pty-reader",
            daemon=True,
        )
        self._reader_thread.start()

    def _preparar_caminhos_winpty(self, env):
        """Prepara os diretórios dos binários antes de carregar pywinpty."""
        raizes = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            raizes.append(meipass)
            raizes.append(os.path.join(meipass, "winpty"))

        especificacao = importlib.util.find_spec("winpty")
        if especificacao is not None:
            raizes.extend(especificacao.submodule_search_locations or ())
            if especificacao.origin:
                raizes.append(os.path.dirname(especificacao.origin))

        diretorios = []
        agente_encontrado = None
        raizes_visitadas = set()
        nomes_binarios = {"winpty-agent.exe", "winpty.dll", "conpty.dll"}
        raiz_meipass = os.path.abspath(meipass) if meipass else None
        for raiz in raizes:
            raiz = os.path.abspath(raiz)
            chave_raiz = os.path.normcase(raiz)
            if chave_raiz in raizes_visitadas or not os.path.isdir(raiz):
                continue
            raizes_visitadas.add(chave_raiz)
            if raiz_meipass and chave_raiz == os.path.normcase(raiz_meipass):
                pastas = [raiz, os.path.join(raiz, "winpty")]
            else:
                pastas = []
                for pasta, subpastas, _ in os.walk(raiz):
                    subpastas[:] = [
                        nome for nome in subpastas
                        if nome.lower() not in {"__pycache__", ".git"}
                    ]
                    pastas.append(pasta)

            for pasta in pastas:
                if not os.path.isdir(pasta):
                    continue
                try:
                    arquivos = os.listdir(pasta)
                except OSError:
                    continue
                por_nome = {nome.lower(): nome for nome in arquivos}
                if not (por_nome.keys() & nomes_binarios):
                    continue
                if pasta not in diretorios:
                    diretorios.append(pasta)
                agente = por_nome.get("winpty-agent.exe")
                if agente and agente_encontrado is None:
                    agente_encontrado = os.path.join(pasta, agente)

        self.winpty_agent_path = agente_encontrado
        prefixo = []
        conhecidos = set()
        for caminho in diretorios:
            normalizado = os.path.normcase(os.path.abspath(caminho))
            if normalizado not in conhecidos:
                prefixo.append(caminho)
                conhecidos.add(normalizado)

        def preceder_path(path_atual):
            partes = [parte for parte in path_atual.split(os.pathsep) if parte]
            partes_filtradas = [
                parte for parte in partes
                if os.path.normcase(os.path.abspath(parte)) not in conhecidos
            ]
            return os.pathsep.join(prefixo + partes_filtradas)

        env["PATH"] = preceder_path(env.get("PATH", os.environ.get("PATH", "")))
        os.environ["PATH"] = preceder_path(os.environ.get("PATH", ""))

        adicionar_dll = getattr(os, "add_dll_directory", None)
        if callable(adicionar_dll):
            for caminho in diretorios:
                try:
                    self._dll_directory_handles.append(adicionar_dll(caminho))
                except (OSError, RuntimeError):
                    logging.getLogger(__name__).debug(
                        "Não foi possível registrar diretório de DLL do WinPTY: %s",
                        caminho,
                        exc_info=True,
                    )

    @staticmethod
    def _garantir_variaveis_windows(env):
        raiz = (
            env.get("SystemRoot")
            or env.get("WINDIR")
            or os.environ.get("SystemRoot")
            or os.environ.get("WINDIR")
            or os.path.join(os.environ.get("SystemDrive", "C:"), "Windows")
        )
        env["SystemRoot"] = env.get("SystemRoot") or raiz
        env["WINDIR"] = env.get("WINDIR") or raiz

    @staticmethod
    def _resolver_powershell_windows(env=None):
        ambiente = env or os.environ
        encontrado = shutil.which(
            "powershell.exe", path=ambiente.get("PATH")
        )
        if encontrado:
            return os.path.abspath(encontrado)

        raiz = (
            ambiente.get("SystemRoot")
            or ambiente.get("WINDIR")
            or os.environ.get("SystemRoot")
            or os.environ.get("WINDIR")
            or os.path.join(os.environ.get("SystemDrive", "C:"), "Windows")
        )
        candidato = os.path.join(
            raiz, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
        )
        return os.path.abspath(candidato)

    def _registrar_erro_leitura_winpty(self, exc):
        mensagem = f"Falha na leitura do PTY WinPTY: {exc}"
        try:
            from LOG_.log import log
            log.erro("pty_backend.py", "_ler_winpty", mensagem)
        except Exception:
            logging.getLogger(__name__).error(mensagem, exc_info=True)

        callback = self._warning_callback
        if callable(callback):
            try:
                callback(mensagem)
            except Exception:
                logging.getLogger(__name__).exception(
                    "Callback de erro do WinPTY falhou."
                )

    def _ler_winpty(self):
        while not self._reader_stop.is_set():
            try:
                data = self._winpty.read(4096)
            except TypeError:
                try:
                    data = self._winpty.read()
                except (OSError, RuntimeError) as exc:
                    self._registrar_erro_leitura_winpty(exc)
                    break
                except Exception as exc:
                    if type(exc).__name__ == "WinptyError":
                        self._registrar_erro_leitura_winpty(exc)
                    break
            except EOFError as exc:
                logging.getLogger(__name__).debug(
                    "Leitura do PTY Winpty encerrada: %s", exc
                )
                break
            except (OSError, RuntimeError) as exc:
                self._registrar_erro_leitura_winpty(exc)
                break
            except Exception as exc:
                if type(exc).__name__ == "WinptyError":
                    self._registrar_erro_leitura_winpty(exc)
                    break
                if not self.esta_ativo():
                    break
                time.sleep(0.02)
                continue

            if data:
                if isinstance(data, str):
                    data = data.encode("utf-8", errors="replace")
                self._reader_output_received.set()
                try:
                    self._reader_queue.put(bytes(data), timeout=0.1)
                except queue.Full:
                    logging.getLogger(__name__).warning(
                        "Buffer de leitura do PTY cheio; descartando bloco de saída."
                    )
            elif not self.esta_ativo():
                break
            else:
                time.sleep(0.02)

        if (
            not self._reader_stop.is_set()
            and self._mode == "winpty"
            and not self._winpty_ativo()
            and not self._reader_output_received.is_set()
        ):
            self._marcar_winpty_morto_sem_saida()

    def _marcar_winpty_morto_sem_saida(self):
        """Sinaliza a morte prematura sem criar objetos Qt na thread leitora."""
        with self._winpty_failure_lock:
            if (
                self._mode != "winpty"
                or self._reader_output_received.is_set()
                or self.winpty_morreu_sem_saida
            ):
                return
            self.winpty_morreu_sem_saida = True
            self.winpty_motivo_falha = "WinPTY morreu antes de produzir saída"
            processo = self._winpty

        self._reader_stop.set()
        fechar = getattr(processo, "close", None)
        if callable(fechar):
            try:
                fechar()
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Fechamento do WinPTY morto ignorado: %s", exc
                )

    def obter_falha_winpty(self):
        """Lê atomicamente o sinal e o motivo da falha prematura do WinPTY."""
        with self._winpty_failure_lock:
            return self.winpty_morreu_sem_saida, self.winpty_motivo_falha

    def _iniciar_qprocess(self, *, cwd, env):
        factory = self._qprocess_factory
        if factory is None:
            from PySide6.QtCore import QProcess

            factory = QProcess

        self.process = factory(self.parent)
        definir_ambiente = getattr(self.process, "setEnvironment", None)
        if callable(definir_ambiente):
            definir_ambiente([f"{chave}={valor}" for chave, valor in env.items()])
        if cwd:
            definir_diretorio = getattr(self.process, "setWorkingDirectory", None)
            if callable(definir_diretorio):
                definir_diretorio(cwd)
        self.process.start(self._command[0], self._command[1:])
        self._mode = "qprocess"
        self.pid = self._obter_pid()

    def _avisar_fallback(self, motivo):
        self.fallback_reason = str(motivo)
        mensagem = (
            f"Terminal iniciado em modo sem TTY interativo via QProcess: {motivo}. "
            "Comandos que exigem TTY podem não funcionar."
        )
        callback = self._warning_callback
        if callable(callback):
            callback(mensagem)
        else:
            logging.getLogger(__name__).warning(mensagem)

    def forcar_fallback_qprocess(self, motivo: str) -> bool:
        """Migra WinPTY para QProcess; deve ser chamado na thread da UI."""
        with self._fallback_lock:
            if self._mode == "qprocess":
                return self.process is not None
            if self._mode != "winpty" or self._fallback_in_progress:
                return False
            self._fallback_in_progress = True

        try:
            self._reader_stop.set()
            self._descartar_winpty_parcial()
            self._iniciar_qprocess(cwd=self._cwd, env=self._env)
        except Exception as exc:
            self.fallback_reason = f"{motivo}; QProcess falhou: {exc}"
            mensagem = (
                "Não foi possível iniciar QProcess após falha do WinPTY: "
                f"{exc}"
            )
            logging.getLogger(__name__).exception(mensagem)
            callback = self._warning_callback
            if callable(callback):
                callback(mensagem)
            return False
        finally:
            with self._fallback_lock:
                self._fallback_in_progress = False

        with self._winpty_failure_lock:
            self.winpty_morreu_sem_saida = False
            self.winpty_motivo_falha = None
        self._avisar_fallback(motivo)
        return True

    def diagnostico_estado(self) -> dict:
        """Retorna o estado atual do processo e dos binários usados."""
        comando = self.resolved_command
        if not comando and self._command:
            comando = self._command[0]
        if comando:
            existe = os.path.isfile(comando)
            if not existe and not os.path.isabs(comando):
                existe = bool(shutil.which(comando, path=self._env.get("PATH")))
        else:
            existe = False
        pid_atual = self._obter_pid()
        if pid_atual is not None:
            self.pid = pid_atual
        return {
            "mode": self._mode,
            "resolved_command": comando,
            "command_exists": bool(existe),
            "pid": self.pid,
            "is_alive": self.esta_ativo(),
            "winpty_agent_path": self.winpty_agent_path,
            "fallback_reason": self.fallback_reason,
        }

    def read_available(self, max_bytes=65536) -> bytes:
        if self._mode == "posix_pty" and self._master_fd is not None:
            blocos = []
            total = 0
            while total < max_bytes:
                try:
                    bloco = os.read(
                        self._master_fd, min(4096, max_bytes - total)
                    )
                except BlockingIOError:
                    break
                except OSError as exc:
                    if exc.errno in {errno.EIO, errno.EBADF}:
                        break
                    raise
                if not bloco:
                    break
                blocos.append(bloco)
                total += len(bloco)
            return b"".join(blocos)

        if self._mode == "winpty":
            blocos = []
            total = 0
            while total < max_bytes:
                try:
                    bloco = self._reader_queue.get_nowait()
                except queue.Empty:
                    break
                blocos.append(bloco)
                total += len(bloco)
            return b"".join(blocos)

        return b""

    def escrever(self, data):
        if self._closed:
            return 0
        if isinstance(data, str):
            data = data.encode("utf-8")
        data = bytes(data)

        if self._mode == "posix_pty" and self._master_fd is not None:
            view = memoryview(data)
            while view:
                escritos = os.write(self._master_fd, view)
                view = view[escritos:]
            return len(data)

        if self._mode == "winpty":
            if not self._winpty_ativo():
                return 0
            try:
                return self._winpty.write(data.decode("utf-8", errors="replace"))
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Escrita no PTY Winpty ignorada: %s", exc
                )
                return 0

        if self._mode == "qprocess":
            return self.process.write(data)

        return 0

    def redimensionar(self, linhas, colunas):
        if self._closed:
            return False
        try:
            linhas, colunas = int(linhas), int(colunas)
        except (TypeError, ValueError, OverflowError):
            return False
        if linhas <= 0 or colunas <= 0:
            return False
        if self._mode == "posix_pty" and self._master_fd is not None:
            import fcntl
            import struct
            import termios

            try:
                fcntl.ioctl(
                    self._master_fd,
                    termios.TIOCSWINSZ,
                    struct.pack("HHHH", linhas, colunas, 0, 0),
                )
                return True
            except OSError:
                return False
        if self._mode == "winpty":
            if not self._winpty_ativo():
                return False
            try:
                self._winpty.setwinsize(linhas, colunas)
                return True
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Redimensionamento do PTY Winpty ignorado: %s", exc
                )
                return False
        return False

    def _winpty_ativo(self) -> bool:
        if self._closed or self._winpty is None:
            return False
        try:
            isalive = getattr(self._winpty, "isalive", None)
            return bool(isalive()) if callable(isalive) else False
        except Exception:
            return False

    def interromper(self):
        if self._closed:
            return False
        if self._mode == "posix_pty":
            if self._master_fd is not None:
                try:
                    grupo = os.tcgetpgrp(self._master_fd)
                except (OSError, AttributeError):
                    grupo = self._session_id
                if grupo:
                    try:
                        os.killpg(grupo, signal.SIGINT)
                        return True
                    except ProcessLookupError:
                        return False
            return False

        if self._mode == "winpty":
            try:
                enviar = getattr(self._winpty, "sendintr", None)
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Interrupção do PTY Winpty indisponível: %s", exc
                )
                enviar = None
            if callable(enviar):
                try:
                    enviar()
                    return True
                except Exception as exc:
                    # O processo pode ter encerrado entre o teste de estado e
                    # o envio. Tente o byte de interrupção, sem propagar erro à UI.
                    logging.getLogger(__name__).debug(
                        "Interrupção do PTY Winpty ignorada: %s", exc
                    )
                    pass
            try:
                escrever = getattr(self._winpty, "write", None)
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Escrita no PTY Winpty indisponível: %s", exc
                )
                escrever = None
            if callable(escrever):
                try:
                    escrever("\x03")
                    return True
                except Exception as exc:
                    logging.getLogger(__name__).debug(
                        "Envio de Ctrl+C ao PTY Winpty ignorado: %s", exc
                    )
                    return False
            return False

        if self._mode == "qprocess":
            # O fallback usa pipes: o byte preserva o comportamento anterior,
            # mas não equivale a uma interrupção de terminal real.
            try:
                self.escrever(b"\x03")
            except (PermissionError, ProcessLookupError, OSError, RuntimeError):
                return False
            return False
        return False

    def esta_ativo(self) -> bool:
        if self._mode == "posix_pty":
            return self.process is not None and self.process.poll() is None
        if self._mode == "winpty":
            alive = getattr(self._winpty, "isalive", None)
            if callable(alive):
                try:
                    return bool(alive())
                except Exception:
                    return False
            return False
        if self._mode == "qprocess":
            try:
                return self.process.state() != self.process.NotRunning
            except (AttributeError, RuntimeError):
                return False
        return False

    def encerrar_arvore(self, timeout=0.8):
        if self._closed:
            return True
        self._closed = True
        if self._mode == "posix_pty":
            sessao = self._session_id
            if sessao:
                self._sinalizar_sessao(sessao, signal.SIGTERM)
                self._aguardar_posix(timeout)
                # Uma shell interativa pode pôr jobs em grupos diferentes;
                # varremos a sessão inteira para não deixar filhos órfãos.
                self._sinalizar_sessao(sessao, signal.SIGKILL)
                self._aguardar_posix(0.3)
            self._fechar_master()
            return True

        if self._mode in {"winpty", "qprocess"}:
            pid = self._obter_pid()
            if self._mode == "winpty":
                try:
                    enviar = getattr(self._winpty, "sendintr", None)
                    if callable(enviar):
                        enviar()
                except Exception as exc:
                    logging.getLogger(__name__).debug(
                        "Interrupção durante fechamento do PTY ignorada: %s",
                        exc,
                    )
                    pass
            else:
                self._encerrar_qprocess(timeout)

            if self._mode == "winpty":
                if pid:
                    self._taskkill(pid, force=False)
                self._aguardar_windows(timeout)
                if pid:
                    self._taskkill(pid, force=True)
                try:
                    if self.esta_ativo():
                        self._terminar_winpty()
                except (AttributeError, PermissionError, ProcessLookupError, OSError, RuntimeError, TypeError):
                    pass
            self._fechar_winpty()
            return True

        return False

    def _encerrar_qprocess(self, timeout):
        processo = self.process
        if processo is None:
            return

        try:
            processo.terminate()
        except (AttributeError, RuntimeError):
            pass
        try:
            processo.waitForFinished(1000)
        except (AttributeError, RuntimeError):
            pass

        pid = self._obter_pid()
        if pid:
            self._taskkill(pid, force=False)
        self._aguardar_windows(timeout)
        if pid:
            self._taskkill(pid, force=True)

        if not self.esta_ativo():
            return
        try:
            processo.kill()
        except (AttributeError, RuntimeError):
            pass
        try:
            processo.waitForFinished(3000)
        except (AttributeError, RuntimeError):
            pass

    @staticmethod
    def _sinalizar_grupo(grupo, sinal):
        try:
            os.killpg(grupo, sinal)
        except ProcessLookupError:
            pass
        except OSError:
            pass

    @classmethod
    def _sinalizar_sessao(cls, sessao, sinal):
        processos = cls._listar_processos_sessao(sessao)
        if not processos:
            cls._sinalizar_grupo(sessao, sinal)
            return
        for pid in processos:
            try:
                os.kill(pid, sinal)
            except (ProcessLookupError, PermissionError, OSError):
                pass

    @staticmethod
    def _listar_processos_sessao(sessao):
        """Retorna PIDs que ainda pertencem à sessão isolada desta shell."""
        proc_root = "/proc"
        if os.path.isdir(proc_root):
            processos = []
            try:
                entradas = os.listdir(proc_root)
            except OSError:
                entradas = []
            for entrada in entradas:
                if not entrada.isdigit():
                    continue
                try:
                    with open(
                        os.path.join(proc_root, entrada, "stat"),
                        encoding="utf-8",
                    ) as arquivo:
                        conteudo = arquivo.read()
                    campos = conteudo[conteudo.rfind(")") + 2 :].split()
                    # Após comm: estado, PPID, grupo, sessão, ...
                    if len(campos) > 3 and int(campos[3]) == int(sessao):
                        processos.append(int(entrada))
                except (OSError, ValueError, IndexError):
                    continue
            if processos:
                return processos

        try:
            resultado = subprocess.run(
                ["ps", "-axo", "pid=,sid="],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                check=False,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        processos = []
        for linha in resultado.stdout.splitlines():
            campos = linha.split()
            if len(campos) != 2:
                continue
            try:
                pid, sid = map(int, campos)
            except ValueError:
                continue
            if sid == int(sessao):
                processos.append(pid)
        return processos

    def _aguardar_posix(self, timeout):
        if self.process is None:
            return
        try:
            self.process.wait(timeout=max(0, timeout))
        except subprocess.TimeoutExpired:
            pass

    def _obter_pid(self):
        processo = self._winpty if self._mode == "winpty" else self.process
        pid = getattr(processo, "pid", None)
        if callable(pid):
            try:
                pid = pid()
            except Exception:
                pid = None
        if not pid:
            obter = getattr(processo, "processId", None)
            if callable(obter):
                try:
                    pid = obter()
                except Exception:
                    pid = None
        try:
            return int(pid) if pid else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _taskkill(pid, *, force):
        comando = ["taskkill", "/PID", str(pid), "/T"]
        if force:
            comando.append("/F")
        try:
            return subprocess.run(
                comando,
                check=False,
                timeout=2,
                **opcoes_processo_sem_console(),
            ).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _terminar_winpty(self) -> None:
        """Tenta fechar o processo sem deixar erros nativos chegarem à janela."""
        processo = self._winpty
        if processo is None:
            return

        try:
            terminar = getattr(processo, "terminate", None)
        except Exception as exc:
            logging.getLogger(__name__).debug(
                "Término do PTY Winpty indisponível: %s", exc
            )
            terminar = None
        if callable(terminar):
            try:
                terminar(force=True)
            except TypeError:
                try:
                    terminar()
                except Exception as exc:
                    logging.getLogger(__name__).debug(
                        "Término do PTY Winpty ignorado: %s", exc
                    )
                    pass
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Término do PTY Winpty ignorado: %s", exc
                )
                pass

        if self.esta_ativo():
            try:
                matar = getattr(processo, "kill", None)
            except Exception as exc:
                logging.getLogger(__name__).debug(
                    "Encerramento forçado do PTY Winpty indisponível: %s",
                    exc,
                )
                matar = None
            if callable(matar):
                try:
                    matar()
                except Exception as exc:
                    logging.getLogger(__name__).debug(
                        "Encerramento forçado do PTY Winpty ignorado: %s", exc
                    )
                    pass

    def _aguardar_windows(self, timeout):
        limite = time.monotonic() + max(0, timeout)
        while self.esta_ativo() and time.monotonic() < limite:
            if self._mode == "qprocess":
                try:
                    self.process.waitForFinished(50)
                except (AttributeError, RuntimeError):
                    break
            else:
                time.sleep(0.05)

    def _fechar_master(self):
        if self._master_fd is not None:
            try:
                os.close(self._master_fd)
            except OSError:
                pass
            self._master_fd = None

    def _fechar_winpty(self):
        self._reader_stop.set()
        try:
            fechar = getattr(self._winpty, "close", None)
        except Exception as exc:
            logging.getLogger(__name__).debug(
                "Fechamento do PTY Winpty indisponível: %s", exc
            )
            fechar = None
        if callable(fechar):
            try:
                fechar()
            except Exception:
                pass
        if self._reader_thread and self._reader_thread.is_alive():
            self._reader_thread.join(timeout=0.2)

    def _descartar_winpty_parcial(self):
        """Não deixa ConPTY vivo se a inicialização do leitor falhar."""
        if self._winpty is None:
            return
        pid = self._obter_pid()
        if pid and self._winpty_ativo():
            self._taskkill(pid, force=True)
        terminar = getattr(self._winpty, "terminate", None)
        if callable(terminar):
            try:
                terminar(force=True)
            except TypeError:
                try:
                    terminar()
                except Exception:
                    pass
            except Exception:
                pass
        self._fechar_winpty()
        self._winpty = None
        self.process = None
        self._reader_thread = None
        self._mode = "not_started"
