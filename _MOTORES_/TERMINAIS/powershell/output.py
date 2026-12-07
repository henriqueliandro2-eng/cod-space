"""Responsabilidades de output do terminal PowerShell."""

from ._shared import *


class OutputMixin:
    def _processar_saida(self, text):
        prompt_qprocess_cwd = None
        prompt_qprocess_concluido = False
        if (
            text
            and self._pty_backend is not None
            and self._pty_backend.mode == "qprocess"
        ):
            (
                text,
                prompt_qprocess_cwd,
                prompt_qprocess_concluido,
            ) = self._filtrar_marcador_prompt_qprocess(text)
            if prompt_qprocess_concluido:
                self._suprimindo_proximo_prompt = True
        if not text and not prompt_qprocess_concluido:
            return
        if self._suprimindo_setup:
            self._buffer_setup += text
            if "HEN_SETUP_OK" in self._buffer_setup:
                # ECO DO SETUP: tudo recebido antes da sentinela pertence ao setup
                # e deve permanecer invisivel ate a confirmacao do PowerShell.
                indice = self._buffer_setup.find("HEN_SETUP_OK")
                resto = self._buffer_setup[indice + len("HEN_SETUP_OK"):]
                self._buffer_setup = ""
                self._setup_watchdog.stop()
                prompt = self._extrair_prompt_terminal(resto)
                if prompt:
                    # Prompt veio no mesmo chunk → exibe direto, sem enviar \r\n
                    self._mostrar_header_limpo(prompt_natural=prompt)
                else:
                    # Prompt ainda não chegou → aguarda próximo readyRead
                    self._aguardando_prompt_natural = True
                    QTimer.singleShot(1000, self._fallback_aguardo_prompt)
            elif self._aguardando_prompt_natural:
                # Próximo readyRead: verifica padrão de prompt do PS
                prompt = self._extrair_prompt_terminal(text)
                if prompt:
                    # Prompt detectado → passa o texto, sem enviar \r\n
                    self._aguardando_prompt_natural = False
                    self._mostrar_header_limpo(prompt_natural=prompt)
                # else: chunk intermediário → descarta, continua aguardando

            return

        # IMP-01: suprime o prompt independente que o PS emite logo após o setup
        if self._suprimindo_proximo_prompt:
            self._suprimindo_proximo_prompt = False
            texto_strip = text.strip()
            # Só suprime se o chunk inteiro for apenas prompt PS (padrão ancorado)
            # Cobre: (.venv) PS C:\...> e PS C:\...> com/sem prefixo
            _PAT_PROMPT = re.compile(
                r'^(\(\S+\)\s+)?PS\s+\S.*>\s*$', re.MULTILINE
            )
            linhas_reais = [l.strip() for l in texto_strip.split('\n') if l.strip()]
            e_so_prompt = (bool(_PAT_PROMPT.search(texto_strip)) and
                           all(_PAT_PROMPT.match(l) for l in linhas_reais)
                           ) if linhas_reais else True
            if e_so_prompt:
                if prompt_qprocess_concluido:
                    self._mostrar_prompt_qprocess(prompt_qprocess_cwd)
                self._mark_input_start()

                return

            # Se tem conteúdo real junto, deixa passar normalmente

        # suprime eco: PS devolve o comando digitado (as vezes com prefixo de prompt)
        if (
            self._ultimo_comando
            and not (self._pty_backend and self._pty_backend.is_tty())
        ):
            linhas = text.split("\n", 1)
            primeira = linhas[0].strip()
            cmd_strip = self._ultimo_comando.strip()
            if primeira == cmd_strip or primeira.endswith("> " + cmd_strip):
                text = linhas[1] if len(linhas) > 1 else ""
                self._ultimo_comando = ""
        # Remove apenas a linha do sentinela, preservando todas as outras quebras
        text = re.sub(r'HEN_SETUP_OK\r?\n?', '', text)
        if text:
            self._inserir_ansi(self._traduzir_saida_sem_prompt(text))
        self._mark_input_start()
        self._detectar_pip_instalado(text)
        self._detectar_servidor(text)
        if prompt_qprocess_concluido:
            self._mostrar_prompt_qprocess(prompt_qprocess_cwd)


    def _filtrar_marcador_prompt_qprocess(self, text):
        marcador = self._qprocess_prompt_marker
        acumulado = self._qprocess_prompt_buffer + text
        linhas = acumulado.splitlines(keepends=True)
        if linhas and not linhas[-1].endswith(("\n", "\r")):
            parcial = linhas.pop()
        else:
            parcial = ""

        visivel = []
        cwd = None
        concluido = False
        for linha in linhas:
            conteudo = linha.rstrip("\r\n")
            if "__HEN_CMD_DONE_" in conteudo:
                if marcador and conteudo.startswith(marcador):
                    cwd = conteudo[len(marcador):].strip()
                    concluido = True
                continue
            visivel.append(linha)

        self._qprocess_prompt_buffer = parcial
        if concluido:
            self._qprocess_prompt_marker = None
            if parcial and re.fullmatch(
                r"(?:\(\S+\)\s+)?PS\s+.+>\s*", parcial.strip()
            ):
                self._qprocess_prompt_buffer = ""
        return "".join(visivel), cwd, concluido


    def _detectar_pip_instalado(self, texto: str) -> None:
        """
        Detecta 'Successfully installed X-ver Y-ver …' no output do terminal.
        Registra somente o primeiro token de cada par (nome sem versão de dependências),
        evitando guardar dependências transitivas — só o que o usuário instalou
        explicitamente está na linha principal do pip.

        Nota: o pip sempre imprime TODOS os pacotes afetados numa única linha.
        Guardamos todos eles porque o usuário pediu exatamente este pacote; as
        dependências aparecem em linhas separadas de "Collecting …" e não disparam
        este regex.
        """
        for m in _RE_PIP_OK.finditer(texto):
            tokens = [token.strip() for token in m.group(1).split() if token.strip()]
            if not tokens:
                continue
            registrar = getattr(
                self._terminal_host, "register_installed_packages", None
            )
            resultado_registro = None
            if callable(registrar):
                resultado_registro = registrar(self.project_path or "", tokens)
            # feedback na status bar: mostra o primeiro pacote da lista
            if tokens:
                nome_principal = tokens[0].rsplit("-", 1)[0]
                mensagem = f"'{nome_principal}' instalado"
                if isinstance(resultado_registro, CapabilityUnavailable):
                    mensagem += f"; metadados não registrados: {resultado_registro.message}"
                self._status(mensagem, 5000)
            # notifica a aba Pacotes para se atualizar
            self._avisar_aba_pacotes()


    def _status(self, msg: str, duracao: int = 0) -> None:
        """Envia mensagem de status pelo contrato do núcleo."""
        exibir = getattr(self._terminal_host, "show_status", None)
        if not callable(exibir):
            return

        resultado = exibir(msg, duracao)
        if isinstance(resultado, CapabilityUnavailable):
            from LOG_.log import log

            log.aviso(
                "terminal_powershell.py",
                "_status",
                "a mensagem não pôde ser encaminhada ao núcleo",
                resultado.message,
            )


    def _avisar_aba_pacotes(self) -> None:
        """Pede ao núcleo a atualização da aba Pacotes, se disponível."""
        atualizar = getattr(
            self._terminal_host, "refresh_package_manager", None
        )
        if callable(atualizar):
            resultado = atualizar()
            if isinstance(resultado, CapabilityUnavailable):
                from LOG_.log import log

                log.debug(
                    "terminal_powershell.py",
                    "_avisar_aba_pacotes",
                    resultado.message,
                )


    def _sincronizar_ancora_saida(self) -> None:
        """Align the redraw cursor with the document's current final line."""
        cursor = self.console.textCursor()
        block = cursor.block()
        self._terminal_output_line_start = block.position()
        self._terminal_output_column = max(0, cursor.position() - block.position())


    def _resetar_saida_terminal(self) -> None:
        self._terminal_output_parser.reset()
        self._terminal_output_line_start = 0
        self._terminal_output_column = 0
        cursor = self.console.textCursor()
        cursor.movePosition(QTextCursor.End)
        self.console.setTextCursor(cursor)


    def _inserir_caractere_saida(self, caractere: str, formato) -> None:
        documento = self.console.document()
        bloco = documento.findBlock(self._terminal_output_line_start)
        if not bloco.isValid():
            bloco = documento.lastBlock()
            self._terminal_output_line_start = bloco.position()

        inicio = bloco.position()
        fim = inicio + max(0, bloco.length() - 1)
        while self._terminal_output_column > fim - inicio:
            cursor = QTextCursor(documento)
            cursor.setPosition(fim)
            cursor.insertText(" ", formato)
            self._terminal_output_column += 1
            bloco = documento.findBlock(inicio)
            fim = inicio + max(0, bloco.length() - 1)

        posicao = min(inicio + self._terminal_output_column, fim)
        cursor = QTextCursor(documento)
        cursor.setPosition(posicao)
        if posicao < fim:
            cursor.movePosition(
                QTextCursor.NextCharacter, QTextCursor.KeepAnchor
            )
        cursor.insertText(caractere, formato)
        self._terminal_output_column = max(
            0, cursor.position() - self._terminal_output_line_start
        )


    def _inserir_texto_saida(self, texto: str, formato) -> tuple[int, int]:
        inicio = self._terminal_output_line_start + self._terminal_output_column
        documento = self.console.document()
        bloco = documento.findBlock(self._terminal_output_line_start)
        if not bloco.isValid():
            bloco = documento.lastBlock()
            self._terminal_output_line_start = bloco.position()
        fim = bloco.position() + max(0, bloco.length() - 1)
        largura = fim - bloco.position()

        if self._terminal_output_column > largura:
            while self._terminal_output_column > largura:
                self._inserir_caractere_saida(" ", formato)
                bloco = documento.findBlock(self._terminal_output_line_start)
                fim = bloco.position() + max(0, bloco.length() - 1)
                largura = fim - bloco.position()

        if self._terminal_output_column >= largura:
            cursor = QTextCursor(documento)
            cursor.setPosition(fim)
            cursor.insertText(texto, formato)
            self._terminal_output_column = (
                cursor.position() - self._terminal_output_line_start
            )
        else:
            for caractere in texto:
                self._inserir_caractere_saida(caractere, formato)

        return inicio, self._terminal_output_line_start + self._terminal_output_column


    def _inserir_chunk_saida(self, chunk: str, formato) -> None:
        matches = [("tb", m) for m in _RE_TRACEBACK.finditer(chunk)]
        matches += [("url", m) for m in _RE_URL.finditer(chunk)]
        matches += [("caminho", m) for m in _RE_CAMINHO.finditer(chunk)]
        matches.sort(key=lambda item: item[1].start())
        if not matches:
            self._inserir_texto_saida(chunk, formato)
            return

        from CONFIGURA_ import COR_INFO

        ultimo = 0
        for tipo, match in matches:
            if match.start() < ultimo:
                continue
            self._inserir_texto_saida(chunk[ultimo:match.start()], formato)
            if tipo == "tb":
                formato_link = QTextCharFormat(formato)
                formato_link.setForeground(
                    tema_global().qcolor("editor.info", COR_INFO)
                )
                formato_link.setFontUnderline(True)
                destino = self._links_erro
                dados = (match.group(1), int(match.group(2)))
            elif tipo == "url":
                formato_link = QTextCharFormat(formato)
                formato_link.setForeground(
                    tema_global().qcolor("terminal.link_url", COR_INFO)
                )
                formato_link.setFontUnderline(True)
                destino = self._links_url
                dados = (match.group(0),)
            else:
                from CONFIGURA_ import COR_SINTAXE_NUMERO
                formato_link = QTextCharFormat(formato)
                formato_link.setForeground(
                    tema_global().qcolor(
                        "terminal.link_caminho", COR_SINTAXE_NUMERO
                    )
                )
                formato_link.setFontUnderline(True)
                destino = self._links_caminho
                dados = (match.group(0),)
            inicio, fim = self._inserir_texto_saida(
                match.group(0), formato_link
            )
            destino.append((inicio, fim, *dados))
            ultimo = match.end()
        self._inserir_texto_saida(chunk[ultimo:], formato)


    def _aplicar_controle_saida(self, tipo: str, valor) -> None:
        documento = self.console.document()
        bloco = documento.findBlock(self._terminal_output_line_start)
        if not bloco.isValid():
            bloco = documento.lastBlock()
            self._terminal_output_line_start = bloco.position()
        inicio = bloco.position()
        fim = inicio + max(0, bloco.length() - 1)

        if tipo == "carriage_return":
            self._terminal_output_column = 0
        elif tipo == "move_column":
            self._terminal_output_column = max(0, int(valor))
        elif tipo == "move_column_delta":
            self._terminal_output_column = max(
                0, self._terminal_output_column + int(valor)
            )
        elif tipo == "clear_line":
            modo = int(valor)
            coluna = min(inicio + self._terminal_output_column, fim)
            if modo == 2:
                selecao_inicio, selecao_fim = inicio, fim
            elif modo == 1:
                selecao_inicio, selecao_fim = inicio, coluna
            else:
                selecao_inicio, selecao_fim = coluna, fim
            cursor = QTextCursor(documento)
            cursor.setPosition(selecao_inicio)
            cursor.setPosition(selecao_fim, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
            bloco = documento.findBlock(inicio)
            self._terminal_output_line_start = bloco.position()
        elif tipo == "newline":
            # A terminal newline advances the row; it must not split stale text
            # to the right of a cursor that was moved for a redraw.
            cursor = QTextCursor(documento)
            cursor.setPosition(fim)
            cursor.insertText("\n")
            self._terminal_output_line_start = cursor.position()
            self._terminal_output_column = 0


    def _inserir_ansi(self, text: str):
        for tipo, valor in self._terminal_output_parser.feed(text):
            if tipo == "text":
                for chunk, formato in _parse_ansi(
                    valor, self._cores_ansi, self._cor_texto, self._cor_fundo
                ):
                    self._inserir_chunk_saida(chunk, formato)
            else:
                self._aplicar_controle_saida(tipo, valor)

        documento = self.console.document()
        bloco = documento.findBlock(self._terminal_output_line_start)
        if not bloco.isValid():
            bloco = documento.lastBlock()
            self._terminal_output_line_start = bloco.position()
        posicao = min(
            bloco.position() + self._terminal_output_column,
            bloco.position() + max(0, bloco.length() - 1),
        )
        cursor = QTextCursor(documento)
        cursor.setPosition(posicao)
        self.console.setTextCursor(cursor)
        self.console.ensureCursorVisible()


    def _mark_input_start(self):
        self._input_start = self.console.textCursor().position()
        self._sincronizar_ancora_saida()


    def _write_colored(self, text: str, color: str):
        console = getattr(self, "console", None)
        if not _qobject_valido(self) or not _qobject_valido(console):
            return
        try:
            cursor = console.textCursor()
            cursor.movePosition(QTextCursor.End)
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            # sem setBackground: herda o fundo do widget (atualiza com o tema)
            cursor.setCharFormat(fmt)
            cursor.insertText(text)
            console.setTextCursor(cursor)
            self._sincronizar_ancora_saida()
            console.ensureCursorVisible()
        except RuntimeError:
            # O processo do terminal pode emitir dados durante deleteLater().
            return


