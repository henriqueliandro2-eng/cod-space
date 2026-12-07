"""Responsabilidades de commands do terminal PowerShell."""

from ._shared import *


class CommandsMixin:
    def enviar_comando(self, cmd: str):
        from _MOTORES_.TERMINAIS.pty_backend import codificar_linha_comando

        if cmd.strip():
            self._ultimo_comando       = cmd
            self._ultimo_cmd_executado = cmd
        if self._pty_backend and self._pty_backend.mode == "qprocess":
            marcador = f"__HEN_CMD_DONE_{uuid.uuid4().hex}__"
            self._qprocess_prompt_marker = marcador
            self._qprocess_prompt_buffer = ""
            comando = cmd.rstrip()
            complemento = (
                f'Write-Output ("{marcador}" + (Get-Location).Path)'
            )
            payload = f"{comando}\n{complemento}" if comando else complemento
            self._pty_backend.escrever(
                codificar_linha_comando(payload, tty=False)
            )
            return
        self._pty_backend.escrever(
            codificar_linha_comando(cmd, tty=self._pty_backend.is_tty())
        )


    def limpar(self):
        self.console.clear()
        self._links_erro.clear()
        self._links_url.clear()
        self._links_caminho.clear()
        self._resetar_saida_terminal()
        self._mark_input_start()


    def set_project_path(self, path: str):
        """Navega para o projeto, ativa o .venv e exibe header limpo."""
        from _MOTORES_.TERMINAIS.pty_backend import codificar_linha_comando

        if not (path and os.path.exists(path)):

            return

        # Guard: bloqueia re-chamada com mesmo projeto ANTES do setup terminar
        # (QTimer 400ms + chamada externa chegam quase juntos — _setup_iniciado
        #  é setado na primeira e bloqueia a segunda, evitando prompt duplo)
        if self._setup_iniciado and self.project_path == path:

            return

        self._setup_iniciado       = True    # marca: setup deste path já foi disparado
        self._setup_concluido      = False   # permite novo header se projeto mudou
        self.project_path          = path
        self._projeto_para_mostrar = path
        self._cwd                  = path    # autocomplete: cwd inicial = raiz do projeto
        self._suprimindo_setup     = True
        self._armar_watchdog_setup()

        python_exe = ""
        obter_python = getattr(
            self._terminal_host, "python_executable", None
        )
        if callable(obter_python):
            resultado_python = obter_python(path)
            if isinstance(resultado_python, str):
                python_exe = resultado_python
        else:
            # Compatibilidade com a criação isolada do widget fora da MainWindow.
            from COMPARTILHADO_.processos.venv_projeto import python_venv_projeto

            python_exe = python_venv_projeto(path)
        self._venv_ativo = bool(python_exe)
        pythonpath = ""
        if python_exe:
            try:
                from COMPARTILHADO_.processos.ambiente_python_projeto import (
                    preparar_ambiente_python_projeto,
                )
                pythonpath = preparar_ambiente_python_projeto(
                    python_exe
                ).get("PYTHONPATH", "")
            except Exception as exc:
                from LOG_.log import log
                log.aviso(
                    "terminal_powershell.py",
                    "set_project_path",
                    "não foi possível preparar os pacotes opcionais "
                    "da _venv_hen_; o Python do projeto permanece selecionado",
                    str(exc),
                )

        if IS_WINDOWS:
            venv_dir   = os.path.join(path, ".venv")
            scripts_dir = os.path.join(venv_dir, "Scripts")

            def _aspas_ps(valor: str) -> str:
                return "'" + valor.replace("'", "''") + "'"

            # Restaura o PATH limpo da sessão e configura a .venv sem executar
            # Activate.ps1; isso funciona mesmo com ExecutionPolicy restritiva.
            partes = [
                "chcp 65001 | Out-Null",
                "$OutputEncoding = [System.Text.Encoding]::UTF8",
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
                "[Console]::InputEncoding  = [System.Text.Encoding]::UTF8",
                "if (-not $global:HEN_BASE_PATH) { $global:HEN_BASE_PATH = $env:PATH }",
                "$env:PATH = $global:HEN_BASE_PATH",
                "Remove-Item Env:PYTHONPATH, Env:PYTHONHOME, Env:PYTHONUSERBASE, Env:VIRTUAL_ENV -ErrorAction SilentlyContinue",
                f"Set-Location -LiteralPath {_aspas_ps(path)}",
            ]
            if self._venv_ativo:
                partes += [
                    f"$env:VIRTUAL_ENV = {_aspas_ps(venv_dir)}",
                    f"$env:PATH = {_aspas_ps(scripts_dir)} + ';' + $env:PATH",
                    'function prompt { "(.venv) PS $($executionContext.SessionState.Path.CurrentLocation)> " }',
                ]
                if pythonpath:
                    partes.append(
                        f"$env:PYTHONPATH = {_aspas_ps(pythonpath)}"
                    )
            partes.append('Write-Host "HEN_SETUP_OK"')
            partes.append("Clear-Host")
            cmd = "; ".join(partes)
            self._pty_backend.escrever(
                codificar_linha_comando(
                    cmd, tty=self._pty_backend.is_tty()
                )
            )

        else:
            path_u   = path.replace("\\", "/")
            activate = os.path.join(path, ".venv", "bin", "activate")
            partes = [
                "if command -v deactivate >/dev/null 2>&1; then deactivate; fi",
                "unset PYTHONPATH PYTHONHOME PYTHONUSERBASE VIRTUAL_ENV",
                f'cd "{path_u}"',
            ]
            if self._venv_ativo:
                partes.append(f'source "{activate}"')
                if pythonpath:
                    import shlex
                    partes.append(
                        f"export PYTHONPATH={shlex.quote(pythonpath)}"
                    )
            partes.append("echo HEN_SETUP_OK")
            self._pty_backend.escrever(
                codificar_linha_comando(
                    " && ".join(partes), tty=self._pty_backend.is_tty()
                )
            )


    def _fallback_aguardo_prompt(self):
        """Fallback IMP-01: prompt não detectado em 1s → pede um novo ao PS."""
        if self._aguardando_prompt_natural:
            self._aguardando_prompt_natural = False
            self._mostrar_header_limpo(prompt_natural="")  # sem prompt → envia \r\n


    def _mostrar_header_limpo(self, prompt_natural: str = ""): # IMP-01: prompt_natural = texto do prompt já capturado pelo PS. # Quando fornecido, é exibido diretamente — sem enviar \r\n ao PS, # eliminando a segunda fonte de prompt que causava o prompt duplo.
        self._aguardando_prompt_natural = False
        self._setup_watchdog.stop()
        self._buffer_setup = ""
        # Guard: impede header duplo (set_project_path chamado 2×)
        if self._setup_concluido:

            return

        self._setup_concluido = True
        self.console.clear()
        self._resetar_saida_terminal()
        if self._projeto_para_mostrar:
            self._write_colored(
                "Copyright (C) Microsoft Corporation. All rights reserved.\n\n",
                self._cor_texto
            )
            self._inserir_ansi("https://github.com/hen-riqls/hen_IDE/blob/main/README.md\n")
            self._write_colored("─" * 60 + "\n\n", "#444444")
            nome_proj = os.path.basename(self._projeto_para_mostrar)
            venv_txt  = "  [.venv ✓]" if self._venv_ativo else "  [sem .venv]"
            self._lbl_barra.setText(f"PowerShell  ·  {nome_proj}{venv_txt}")
        if self._pty_backend and not self._pty_backend.is_tty():
            self._lbl_barra.setToolTip(
                getattr(self, "_fallback_sem_tty", "Modo sem TTY interativo.")
            )
            if "sem TTY" not in self._lbl_barra.text():
                self._lbl_barra.setText(self._lbl_barra.text() + " · sem TTY")
            self._write_colored(
                "[hen] Aviso: este terminal está em modo sem TTY interativo; "
                "comandos que exigem TTY podem não funcionar.\n",
                "#e5c07b",
            )
        self._suprimindo_setup = False
        modo_qprocess = bool(
            self._pty_backend and self._pty_backend.mode == "qprocess"
        )
        if modo_qprocess:
            self._mostrar_prompt_qprocess()
        elif prompt_natural:
            # Exibe o prompt já capturado — sem disparar novo readyRead
            self._inserir_ansi(prompt_natural)
            # PS ainda vai emitir seu prompt independente uma vez → suprime
            self._suprimindo_proximo_prompt = IS_WINDOWS
        else:
            # Fallback (prompt não detectado a tempo): pede um novo ao shell.
            terminador = b"\r" if self._pty_backend.is_tty() else b"\n"
            self._pty_backend.escrever(terminador)
        self._mark_input_start()
        # ── hook de tarefa: envia o comando pendente após setup ──────────
        if self._comando_tarefa:
            from PySide6.QtCore import QTimer
            _cmd = self._comando_tarefa
            self._comando_tarefa = ""
            QTimer.singleShot(80, lambda: self.enviar_comando(_cmd))


    def _encontrar_arquivo_projeto(self, nome: str) -> str:
        """Busca <nome> dentro de self.project_path. Retorna caminho absoluto ou ''."""
        if not self.project_path or not os.path.exists(self.project_path):

            return ""

        # caminho absoluto direto
        if os.path.isabs(nome) and os.path.isfile(nome):

            return nome

        # relativo ao projeto
        cand = os.path.join(self.project_path, nome)
        if os.path.isfile(cand):

            return os.path.normpath(cand)

        # busca recursiva (máx 4 níveis, ignora pastas de sistema)
        _ignorar = {'.venv', '__pycache__', '.git', 'node_modules'}
        nome_low = nome.lower()
        for raiz, dirs, arqs in os.walk(self.project_path):
            dirs[:] = [d for d in dirs if d not in _ignorar]
            nivel   = raiz.replace(self.project_path, '').count(os.sep)
            if nivel >= 4:
                dirs.clear()
            for arq in arqs:
                if arq.lower() == nome_low:

                    return os.path.normpath(os.path.join(raiz, arq))

        return ""


    def _setup_encoding_sem_projeto(self):
        """Configura encoding UTF-8 quando iniciado sem projeto."""
        from _MOTORES_.TERMINAIS.pty_backend import codificar_linha_comando

        self._suprimindo_setup = True
        self._armar_watchdog_setup()
        if IS_WINDOWS:
            cmd = (
                "chcp 65001 | Out-Null; "
                "$OutputEncoding = [System.Text.Encoding]::UTF8; "
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "[Console]::InputEncoding  = [System.Text.Encoding]::UTF8; "
                'Write-Host "HEN_SETUP_OK"; Clear-Host'
            )
            self._pty_backend.escrever(
                codificar_linha_comando(
                    cmd, tty=self._pty_backend.is_tty()
                )
            )
        else:
            self._pty_backend.escrever(
                codificar_linha_comando(
                    "echo HEN_SETUP_OK", tty=self._pty_backend.is_tty()
                )
            )


