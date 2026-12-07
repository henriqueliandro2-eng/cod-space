"""Responsabilidades de session do terminal PowerShell."""

from ._shared import *


class SessionMixin:
    def _iniciar_processo(self):
        from _MOTORES_.TERMINAIS.pty_backend import PtyBackend
        from COMPARTILHADO_.processos.ambiente_python_projeto import (
            limpar_ambiente_python_herdado,
        )
        env = dict(os.environ)
        ambiente_limpo = limpar_ambiente_python_herdado()
        for chave in ("PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "VIRTUAL_ENV"):
            env.pop(chave, None)
        env["PATH"] = ambiente_limpo["PATH"]
        env["TERM"] = "xterm-256color"
        env["PYTHONIOENCODING"] = "utf-8"
        if IS_WINDOWS:
            env["PYTHONUTF8"] = "1"

        self._pty_backend = PtyBackend(
            parent=self,
            warning_callback=self.aviso_backend.emit,
        )
        if IS_WINDOWS:
            self._pty_backend._garantir_variaveis_windows(env)
            program = self._pty_backend._resolver_powershell_windows(env)
            args = ["-NoLogo", "-NoProfile", "-NoExit"]
        else:
            program = os.environ.get("SHELL", "/bin/bash")
            args = []

        self._pty_backend.iniciar(program, args, env=env)
        self.process = self._pty_backend.process
        if self._pty_backend.mode == "qprocess":
            self._conectar_sinais_qprocess(self.process)
        else:
            self._pty_timer = QTimer(self)
            self._pty_timer.setInterval(20)
            self._pty_timer.timeout.connect(self._ler_pty)
            self._pty_timer.start()
            self._pty_backend.redimensionar(24, 80)
            QTimer.singleShot(0, self._redimensionar_pty)

        if self.project_path:
            _pp = self.project_path
            QTimer.singleShot(400, lambda: self.set_project_path(_pp))
        else:
            # sem projeto: configura encoding silenciosamente
            QTimer.singleShot(400, self._setup_encoding_sem_projeto)


    def _conectar_sinais_qprocess(self, processo):
        if processo is None:
            return False
        if self._qprocess_sinais_ativos is processo:
            return True
        for nome_sinal, callback in (
            ("readyReadStandardOutput", self._ler_saida),
            ("readyReadStandardError", self._ler_erro),
            ("errorOccurred", self._qprocess_com_erro),
            ("finished", self._qprocess_finalizado),
        ):
            sinal = getattr(processo, nome_sinal, None)
            conectar = getattr(sinal, "connect", None)
            if not callable(conectar):
                return False
            conectar(callback)
        self._qprocess_sinais_ativos = processo
        return True


    def _ativar_fallback_qprocess(self, motivo: str) -> bool:
        """Migra para QProcess na thread da UI e reinicia o setup do shell."""
        backend = self._pty_backend
        if backend is None:
            return False
        if backend.mode == "qprocess":
            return self.process is backend.process
        if backend.mode != "winpty" or self._fallback_qprocess_ativando:
            return False

        self._fallback_qprocess_ativando = True
        try:
            timer = self._pty_timer
            self._pty_timer = None
            if _qobject_valido(timer):
                timer.stop()
                timer.deleteLater()
            self._setup_watchdog.stop()

            if not backend.forcar_fallback_qprocess(motivo):
                self._write_colored(
                    "[hen] Não foi possível ativar o fallback QProcess.\n",
                    "#e06c75",
                )
                return False

            self.process = backend.process
            if not self._conectar_sinais_qprocess(self.process):
                backend.encerrar_arvore()
                self.process = None
                self._write_colored(
                    "[hen] Não foi possível conectar os sinais do QProcess.\n",
                    "#e06c75",
                )
                return False

            self._fallback_qprocess_setup_pendente = True
            started = getattr(self.process, "started", None)
            conectar = getattr(started, "connect", None)
            if callable(conectar):
                conectar(self._ao_qprocess_fallback_iniciado)

            try:
                em_execucao = (
                    self.process.state() == QProcess.ProcessState.Running
                )
            except (AttributeError, RuntimeError):
                em_execucao = False
            if em_execucao:
                QTimer.singleShot(0, self._ao_qprocess_fallback_iniciado)
            return True
        finally:
            self._fallback_qprocess_ativando = False


    def _ao_qprocess_fallback_iniciado(self):
        if (
            not self._fallback_qprocess_setup_pendente
            or self._pty_backend is None
            or self._pty_backend.mode != "qprocess"
        ):
            return

        self._fallback_qprocess_setup_pendente = False
        self._suprimindo_setup = True
        self._buffer_setup = ""
        self._setup_concluido = False
        self._setup_iniciado = False
        self._aguardando_prompt_natural = False
        self._suprimindo_proximo_prompt = False
        self._setup_watchdog.stop()

        if self.project_path:
            self.set_project_path(self.project_path)
        else:
            self._setup_encoding_sem_projeto()


    def _avisar_fallback_sem_tty(self, mensagem):
        self._fallback_sem_tty = mensagem
        try:
            from LOG_.log import log
            log.aviso("terminal_powershell.py", "_iniciar_processo", mensagem)
        except Exception:
            pass
        label = getattr(self, "_lbl_barra", None)
        modo = getattr(self._pty_backend, "mode", "")
        try:
            if _qobject_valido(label):
                label.setToolTip(mensagem)
                if modo == "qprocess":
                    label.setText("PowerShell  ·  hen IDE  ·  modo sem TTY")
                else:
                    label.setText("PowerShell  ·  hen IDE  ·  erro no WinPTY")
        except RuntimeError:
            pass
        self._write_colored(f"[hen] Aviso: {mensagem}\n", "#e5c07b")


    def _qprocess_com_erro(self, erro=None):
        processo = getattr(self, "process", None)
        detalhe = ""
        try:
            detalhe = processo.errorString() if processo is not None else ""
        except (RuntimeError, AttributeError):
            pass
        sufixo = (
            f": {detalhe}"
            if detalhe
            else (f" ({erro})" if erro is not None else "")
        )
        self._write_colored(
            f"[hen] Erro no processo do terminal{sufixo}.\n",
            "#e06c75",
        )
        self._mark_input_start()


    def _qprocess_finalizado(self, codigo=0, status=0):
        try:
            codigo = int(codigo)
            status = int(status)
        except (TypeError, ValueError):
            codigo, status = 0, 0
        if codigo != 0 or status != 0:
            self._write_colored(
                f"[hen] O processo do terminal encerrou com erro "
                f"(código {codigo}, status {status}).\n",
                "#e06c75",
            )
            self._mark_input_start()


    def _escrever_diagnostico_setup(self, texto, cor="#e5c07b"):
        if texto:
            self._inserir_ansi(self._traduzir_saida_sem_prompt(texto))
        self._write_colored(
            "[hen] Aviso: a configuração inicial não confirmou "
            "HEN_SETUP_OK em 2500 ms. ",
            cor,
        )
        backend = getattr(self, "_pty_backend", None)
        modo_backend = getattr(backend, "mode", "")
        modo = {
            "winpty": "WinPTY",
            "qprocess": "QProcess sem TTY",
            "posix_pty": "PTY POSIX",
        }.get(modo_backend, "backend indisponível")
        self._write_colored(f"Modo ativo: {modo}.\n", cor)
        backend = getattr(self, "_pty_backend", None)
        diagnosticar = getattr(backend, "diagnostico_estado", None)
        if callable(diagnosticar):
            try:
                diagnostico = diagnosticar()
                existe = "sim" if diagnostico.get("command_exists") else "não"
                vivo = "sim" if diagnostico.get("is_alive") else "não"
                detalhes = (
                    f"[hen] Diagnóstico: executável="
                    f"{diagnostico.get('resolved_command') or 'indisponível'}; "
                    f"existe={existe}; pid={diagnostico.get('pid')}; "
                    f"vivo={vivo}; "
                    f"agente_winpty="
                    f"{diagnostico.get('winpty_agent_path') or 'não encontrado'}; "
                    f"motivo_fallback="
                    f"{diagnostico.get('fallback_reason') or 'nenhum'}.\n"
                )
                self._write_colored(detalhes, cor)
            except Exception as exc:
                self._write_colored(
                    f"[hen] Diagnóstico do backend indisponível: {exc}\n",
                    "#e06c75",
                )
        self._mark_input_start()


    def _armar_watchdog_setup(self):
        self._buffer_setup = ""
        self._setup_watchdog.start(2500)


    def _ao_timeout_setup(self):
        backend = self._pty_backend
        if backend is not None and backend.mode == "winpty":
            diagnostico = backend.diagnostico_estado()
            if not diagnostico.get("is_alive", False):
                _, motivo_sinalizado = backend.obter_falha_winpty()
                motivo = (
                    motivo_sinalizado
                    or "WinPTY morreu após spawn"
                )
                self._ativar_fallback_qprocess(motivo)
                return
        if not self._suprimindo_setup:
            return
        self._suprimindo_setup = False
        self._aguardando_prompt_natural = False
        self._buffer_setup = ""
        self._escrever_diagnostico_setup("")


    def _liberar_setup_por_timeout(self):
        """Compatibilidade com chamadas e testes anteriores."""
        self._ao_timeout_setup()


    def _ler_saida(self):
        raw  = self.process.readAllStandardOutput().data()
        text = self._stdout_decoder.decode(raw)
        self._processar_saida(text)


    def _ler_pty(self):
        if self._pty_backend is None:
            return
        morreu, motivo = self._pty_backend.obter_falha_winpty()
        if morreu:
            self._ativar_fallback_qprocess(
                motivo or "WinPTY morreu antes de produzir saída"
            )
            return
        raw = self._pty_backend.read_available()
        text = self._pty_decoder.decode(raw)
        self._processar_saida(text)


    def _ler_erro(self):
        raw  = self.process.readAllStandardError().data()
        text = self._stderr_decoder.decode(raw)
        if self._suprimindo_setup:
            self._processar_saida(text)
            return
        text = self._traduzir_saida_sem_prompt(text)
        if not text:
            return

        text = re.sub(r'HEN_SETUP_OK\r?\n?', '', text)
        self._inserir_ansi(text)
        self._mark_input_start()
        # pip às vezes imprime "Successfully installed" no stderr também
        self._detectar_pip_instalado(text)
        # uvicorn, flask e outros logam a URL de escuta no stderr
        self._detectar_servidor(text)


    def encerrar_sessao(self):
        """Encerra a árvore pertencente ao terminal, sem alterar a ação Limpar."""
        timer = self._pty_timer
        self._pty_timer = None
        if _qobject_valido(timer):
            try:
                timer.stop()
            except (RuntimeError, TypeError):
                pass
            try:
                timer.deleteLater()
            except (RuntimeError, TypeError):
                pass

        backend = self._pty_backend
        self._pty_backend = None
        if backend is not None:
            backend.encerrar_arvore()


    def _redimensionar_pty(self):
        console = getattr(self, "console", None)
        if (
            console is None
            or self._pty_backend is None
            or not self._pty_backend.is_tty()
        ):
            return
        metrics = console.fontMetrics()
        largura = max(1, metrics.averageCharWidth())
        altura = max(1, metrics.height())
        viewport = console.viewport().size()
        colunas = max(20, viewport.width() // largura)
        linhas = max(5, viewport.height() // altura)
        if linhas <= 0 or colunas <= 0:
            return
        try:
            self._pty_backend.redimensionar(linhas, colunas)
        except Exception as exc:
            try:
                from LOG_.log import log
                log.aviso(
                    "terminal_powershell.py",
                    "_redimensionar_pty",
                    f"PTY indisponível durante o redimensionamento: {exc}",
                )
            except Exception:
                pass


    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._redimensionar_pty)


    def closeEvent(self, event): # Reset defensivo: garante que flags de supressão não fiquem travados
        self._suprimindo_setup           = False
        self._aguardando_prompt_natural  = False
        self._suprimindo_proximo_prompt  = False
        self._buffer_setup               = ""
        setup_watchdog = getattr(self, "_setup_watchdog", None)
        if _qobject_valido(setup_watchdog):
            try:
                setup_watchdog.stop()
            except (RuntimeError, TypeError):
                pass
        try:
            self.console.viewport().removeEventFilter(self)
            self.console.removeEventFilter(self)
        except RuntimeError:
            pass
        self.encerrar_sessao()
        event.accept()


