"""Responsabilidades de input do terminal PowerShell."""

from ._shared import *


class InputMixin:
    _RE_CD = __import__('re').compile(
        r'^\s*(?:cd|Set-Location|sl)\s+[\'"]?([^\'"]+)[\'"]?\s*$',
        __import__('re').IGNORECASE,
    )
    _RE_IMPORT_CTX = __import__('re').compile(
        r'^\s*(?:import|from)\s+([\w.]*)$',
        __import__('re').IGNORECASE,
    )

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        from LOG_.log import log
        try:
            viewport = self.console.viewport()
        except RuntimeError:

            return False

        if obj is viewport:
            if event.type() == QEvent.MouseButtonPress:
                self.console.setFocus()
                log.info("terminal_powershell.py", "eventFilter", "clique no viewport → setFocus")
                if event.button() == Qt.LeftButton:
                    pos_cursor = self.console.cursorForPosition(event.pos()).position()
                    for ini, fim, arquivo, linha in self._links_erro:
                        if ini <= pos_cursor <= fim:
                            self.navegar_para_erro.emit(arquivo, linha)

                            return True

                    for ini, fim, url in self._links_url:
                        if ini <= pos_cursor <= fim:
                            from PySide6.QtCore import QUrl
                            QDesktopServices.openUrl(QUrl(url))

                            return True

                    for ini, fim, _caminho in self._links_caminho:
                        if ini <= pos_cursor <= fim:
                            _p = os.path.normpath(_caminho)
                            from PySide6.QtCore import QUrl
                            if os.path.isdir(_p):
                                QDesktopServices.openUrl(QUrl.fromLocalFile(_p))
                            elif os.path.isfile(_p):
                                self.navegar_para_erro.emit(_p, 1)

                            return True

            if event.type() == QEvent.MouseMove:
                ctrl = bool(event.modifiers() & Qt.ControlModifier)
                pos_cursor = self.console.cursorForPosition(event.pos()).position()
                sobre_link = False
                for ini, fim, arquivo, linha in self._links_erro:
                    if ini <= pos_cursor <= fim:
                        sobre_link = True
                        self.console.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                        nome = os.path.basename(arquivo)
                        dica = f"{nome}  —  linha {linha}\n{arquivo}"
                        if ctrl: dica += "\n\u2192 Ctrl+Click: abrir no editor"
                        QToolTip.showText(event.globalPos(), dica, self.console.viewport())
                        break
                if not sobre_link:
                    for ini, fim, url in self._links_url:
                        if ini <= pos_cursor <= fim:
                            sobre_link = True
                            self.console.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                            dica = url + ("\n\u2192 Ctrl+Click: abrir navegador" if ctrl else "")
                            QToolTip.showText(event.globalPos(), dica, self.console.viewport())
                            break
                if not sobre_link:
                    for ini, fim, _caminho in self._links_caminho:
                        if ini <= pos_cursor <= fim:
                            _p = os.path.normpath(_caminho)
                            if os.path.exists(_p):
                                sobre_link = True
                                self.console.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                                if os.path.isdir(_p):
                                    acao = "\u2192 Ctrl+Click: abrir no Explorer" if ctrl else "Abrir pasta"
                                    dica = f"{acao}\n{_p}"
                                else:
                                    acao = "\u2192 Ctrl+Click: abrir no editor" if ctrl else os.path.basename(_p)
                                    dica = f"{acao}\n{_p}"
                                QToolTip.showText(event.globalPos(), dica, self.console.viewport())
                            break
                if not sobre_link:
                    self.console.viewport().setCursor(Qt.CursorShape.IBeamCursor)
                    QToolTip.hideText()

                return False

            if event.type() == QEvent.ContextMenu:
                self._mostrar_menu_contexto(event.globalPos())

                return True

        if obj is self.console:
            # IMP-03: bloqueia Ctrl+F global (QAction da IDE) quando o terminal tem foco
            # ShortcutOverride dispara ANTES do QAction → accept() impede a IDE de consumir
            if event.type() == QEvent.ShortcutOverride:
                key = event.key()
                mod = event.modifiers()
                if key == Qt.Key_F and (mod & Qt.ControlModifier):
                    event.accept()

                    return True

            if event.type() == QEvent.KeyPress:

                return self._tratar_tecla(event)

        return super().eventFilter(obj, event)


    def _mostrar_menu_contexto(self, pos_global):
        from COMPARTILHADO_.UTILITARIOS.hen_context_menu import henContextMenu
        from PySide6.QtWidgets import QApplication
        tem_sel = self.console.textCursor().hasSelection()

        def _colar():
            texto = QApplication.clipboard().text()
            if texto:
                cursor = self.console.textCursor()
                cursor.movePosition(QTextCursor.End)
                self.console.setTextCursor(cursor)
                self._insert_char(texto)

        itens = [
            ("Copiar",        "mdi.content-copy",  self.console.copy),
            ("Colar",         "mdi.content-paste", _colar),
            None,
            ("Selecionar Tudo", "mdi.select-all",  self.console.selectAll),
            None,
            ("Limpar",        "mdi.delete-sweep",  self.limpar),
        ]

        menu = henContextMenu(parent=self, itens=itens)
        menu.acao("Copiar").setEnabled(tem_sel)
        menu.exec(pos_global)


    def _tratar_tecla_pty(self, event) -> bool:
        """Send keys directly to a real PTY; the shell owns input echo/redraw."""
        from _MOTORES_.TERMINAIS.pty_backend import (
            codificar_linha_comando,
            codificar_tecla_pty,
            tratar_ctrl_c,
        )

        key = event.key()
        mod = event.modifiers()
        text = event.text()

        if key == Qt.Key_C and mod & Qt.ControlModifier:
            tratar_ctrl_c(
                self.console.textCursor().hasSelection(),
                self.console.copy,
                self._pty_backend.interromper,
            )
            return True
        if key == Qt.Key_L and mod & Qt.ControlModifier:
            self.limpar()
            return True
        if key == Qt.Key_F and mod & Qt.ControlModifier:
            self._toggle_busca()
            return True

        if key in (Qt.Key_Return, Qt.Key_Enter):
            QToolTip.hideText()
            comando = self._pty_input_buffer
            if comando.strip():
                self._historico.append(comando)
                self._ultimo_comando = comando
                self._ultimo_cmd_executado = comando
            self._hist_idx = -1

            abrir = re.match(
                r"abrir\s+(.+)", comando.strip(), re.IGNORECASE
            )
            if abrir:
                # Ctrl+U clears the interactive shell's current line without
                # submitting it; the built-in command remains local to the IDE.
                self._pty_backend.escrever(b"\x15")
                nome = abrir.group(1).strip().strip('"\'')
                caminho = self._encontrar_arquivo_projeto(nome)
                if caminho:
                    self._write_colored(
                        f"[hen] Abrindo {caminho}\n", self._cor_cursor
                    )
                    self.abrir_arquivo_solicitado.emit(caminho)
                else:
                    self._write_colored(
                        f"[hen] Arquivo não encontrado: {nome}\n",
                        "#e06c75",
                    )
            else:
                comando_shell = comando.strip()
                corrigido = comando_shell
                if (
                    corrigido.lower().endswith(".ps1")
                    and not corrigido.startswith((".\\", "./"))
                    and "\\" not in corrigido
                    and "/" not in corrigido
                ):
                    corrigido = ".\\" + corrigido
                if corrigido != comando_shell:
                    # The typed version is already in PSReadLine's buffer.
                    # Replace that line once, then submit with one carriage return.
                    self._pty_backend.escrever(
                        b"\x15"
                        + codificar_linha_comando(corrigido, tty=True)
                    )
                else:
                    self._pty_backend.escrever(
                        codificar_tecla_pty("enter", windows=IS_WINDOWS)
                    )
                self._atualizar_cwd_por_comando(corrigido)

            self._pty_input_buffer = ""
            self._pty_input_cursor = 0
            self._mark_input_start()
            return True

        nomes_tecla = {
            Qt.Key_Backspace: "backspace",
            Qt.Key_Delete: "delete",
            Qt.Key_Up: "up",
            Qt.Key_Down: "down",
            Qt.Key_Right: "right",
            Qt.Key_Left: "left",
            Qt.Key_Home: "home",
            Qt.Key_End: "end",
            Qt.Key_PageUp: "page_up",
            Qt.Key_PageDown: "page_down",
            Qt.Key_Tab: "tab",
            Qt.Key_Escape: "escape",
        }
        nome_tecla = nomes_tecla.get(key, "text")
        sequencia = codificar_tecla_pty(
            nome_tecla,
            text,
            windows=IS_WINDOWS,
            control=bool(mod & Qt.ControlModifier),
        )

        if key == Qt.Key_Backspace:
            if self._pty_input_cursor > 0:
                self._pty_input_buffer = (
                    self._pty_input_buffer[:self._pty_input_cursor - 1]
                    + self._pty_input_buffer[self._pty_input_cursor:]
                )
                self._pty_input_cursor -= 1
        elif key == Qt.Key_Delete:
            if self._pty_input_cursor < len(self._pty_input_buffer):
                self._pty_input_buffer = (
                    self._pty_input_buffer[:self._pty_input_cursor]
                    + self._pty_input_buffer[self._pty_input_cursor + 1:]
                )
        elif key == Qt.Key_Left:
            self._pty_input_cursor = max(0, self._pty_input_cursor - 1)
        elif key == Qt.Key_Right:
            self._pty_input_cursor = min(
                len(self._pty_input_buffer), self._pty_input_cursor + 1
            )
        elif key == Qt.Key_Home:
            self._pty_input_cursor = 0
        elif key == Qt.Key_End:
            self._pty_input_cursor = len(self._pty_input_buffer)
        elif key in (Qt.Key_Up, Qt.Key_Down):
            # PSReadLine owns shell history; the local copy is no longer exact.
            self._pty_input_buffer = ""
            self._pty_input_cursor = 0
        elif text and not mod & (
            Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier
        ):
            self._pty_input_buffer = (
                self._pty_input_buffer[:self._pty_input_cursor]
                + text
                + self._pty_input_buffer[self._pty_input_cursor:]
            )
            self._pty_input_cursor += len(text)
        elif mod & Qt.ControlModifier and key == Qt.Key_U:
            self._pty_input_buffer = ""
            self._pty_input_cursor = 0

        if sequencia:
            self._pty_backend.escrever(sequencia)
        # Do not let QTextEdit add a second, local copy of terminal input.
        return True


    def _tratar_tecla(self, event):
        from _MOTORES_.TERMINAIS.pty_backend import tratar_ctrl_c

        if self._pty_backend is not None and self._pty_backend.is_tty():
            return self._tratar_tecla_pty(event)

        key  = event.key()
        mod  = event.modifiers()
        text = event.text()

        if key != Qt.Key_Tab and self._tab_ciclando:
            self._tab_ciclando = False
            self._tab_matches  = []
            self._tab_idx      = -1

        if key in (Qt.Key_Return, Qt.Key_Enter):
            QToolTip.hideText()
            cursor = self.console.textCursor()
            cursor.movePosition(QTextCursor.End)
            end_pos = cursor.position()
            cursor.setPosition(self._input_start)
            cursor.setPosition(end_pos, QTextCursor.KeepAnchor)
            cmd = cursor.selectedText().replace('\u2029', '\n')
            cursor.movePosition(QTextCursor.End)
            self.console.setTextCursor(cursor)
            self.console.insertPlainText("\n")
            if cmd.strip():
                self._historico.append(cmd)
                self._ultimo_comando = cmd
                self._ultimo_cmd_executado = cmd
            self._hist_idx = -1
            # Comando hen: "abrir <arquivo>" — abre no editor sem enviar ao PS
            _abrir_m = __import__('re').match(
                r'abrir\s+(.+)', cmd.strip(), __import__('re').IGNORECASE
            )
            if _abrir_m:
                _nome_arq    = _abrir_m.group(1).strip().strip('"\'')
                _caminho_arq = self._encontrar_arquivo_projeto(_nome_arq)
                if _caminho_arq:
                    self._write_colored(
                        f"[hen] Abrindo {_caminho_arq}\n", self._cor_cursor
                    )
                    self.abrir_arquivo_solicitado.emit(_caminho_arq)
                else:
                    self._write_colored(
                        f"[hen] Arquivo não encontrado: {_nome_arq}\n", "#e06c75"
                    )
                self._mark_input_start()

                return True

            self._atualizar_cwd_por_comando(cmd)

            # Fix: .ps1 digitado sem prefixo .\ nao e reconhecido pelo PowerShell
            _cmd_env = cmd.strip()
            if (_cmd_env.lower().endswith(".ps1")
                    and not _cmd_env.startswith(".\\") and not _cmd_env.startswith("./")
                    and "\\" not in _cmd_env and "/" not in _cmd_env):
                _cmd_env = ".\\" + _cmd_env
            self.enviar_comando(_cmd_env)
            self._mark_input_start()

            return True

        if key == Qt.Key_Backspace:
            if self.console.textCursor().position() <= self._input_start:

                return True

            QTimer.singleShot(0, self._atualizar_dica_autocomplete)

            return False

        if key == Qt.Key_Up:
            if self._historico:
                self._hist_idx = min(self._hist_idx + 1, len(self._historico) - 1)
                self._set_input(self._historico[-(self._hist_idx + 1)])
                self._atualizar_dica_autocomplete()

            return True

        if key == Qt.Key_Down:
            if self._hist_idx > 0:
                self._hist_idx -= 1
                self._set_input(self._historico[-(self._hist_idx + 1)])
            else:
                self._hist_idx = -1
                self._set_input("")
            self._atualizar_dica_autocomplete()

            return True

        if key == Qt.Key_Tab and not mod & (Qt.ControlModifier | Qt.ShiftModifier):
            self._tratar_tab()

            return True

        if key == Qt.Key_Escape:
            QToolTip.hideText()

            return True

        if key == Qt.Key_C and mod & Qt.ControlModifier:
            tratar_ctrl_c(
                self.console.textCursor().hasSelection(),
                self.console.copy,
                self._pty_backend.interromper,
            )

            return True

        if key == Qt.Key_L and mod & Qt.ControlModifier:
            self.limpar()

            return True

        if key == Qt.Key_F and mod & Qt.ControlModifier:
            self._toggle_busca()

            return True

        if key == Qt.Key_Left:
            if self.console.textCursor().position() <= self._input_start:

                return True

            return False

        if text and not mod & Qt.ControlModifier:
            if self.console.textCursor().position() < self._input_start:
                cursor = self.console.textCursor()
                cursor.movePosition(QTextCursor.End)
                self.console.setTextCursor(cursor)
            self._insert_char(text)
            self._atualizar_dica_autocomplete()

            return True

        return False


    def _atualizar_cwd_por_comando(self, cmd: str) -> None:
        """Rastreia cd/Set-Location para manter self._cwd correto (best-effort)."""
        m = self._RE_CD.match(cmd)
        if not m or not self._cwd:

            return

        alvo = m.group(1).strip()
        novo = alvo if os.path.isabs(alvo) else os.path.normpath(os.path.join(self._cwd, alvo))
        if os.path.isdir(novo):
            self._cwd = novo


    def _cursor_no_fim_da_linha(self) -> bool:
        """
        True só quando o cursor está exatamente no fim do documento.
        Tab-completion e a dica só operam nessa condição — evitar completar
        no meio da linha (depois de mover com ←) é o que causava corrupção
        de texto (caracteres duplicados/glifo de caixa) ao misturar a lógica
        de 'substituir até o fim' com um cursor que não estava no fim.
        """
        cursor = self.console.textCursor()
        fim = QTextCursor(self.console.document())
        fim.movePosition(QTextCursor.End)

        return cursor.position() == fim.position()


    def _prefixo_atual(self):
        """Retorna (texto_da_linha_ate_o_cursor, prefixo_da_palavra, pos_inicio_prefixo)."""
        cursor = self.console.textCursor()
        pos = cursor.position()
        if pos < self._input_start:

            return "", "", pos

        c2 = self.console.textCursor()
        c2.setPosition(self._input_start)
        c2.setPosition(pos, QTextCursor.KeepAnchor)
        linha = c2.selectedText().replace('\u2029', '\n')
        i = len(linha)
        while i > 0 and linha[i - 1] not in (' ', '\t'):
            i -= 1
        prefixo = linha[i:]

        return linha, prefixo, self._input_start + i


    def _listar_arquivos_cwd(self, prefixo: str) -> list:
        """
        Nomes de arquivos/pastas que batem com o prefixo, dentro do diretório atual
        do terminal. Suporta caminho com subpasta (ex: 'models\\liv') — nesse caso
        lista dentro de 'models\\' e devolve o candidato já com o prefixo de volta,
        para o Tab completar 'models\\livros.py' e não só 'livros.py'.
        """
        base = self._cwd or self.project_path
        if not base or not os.path.isdir(base):

            return []

        sep_pos = max(prefixo.rfind('/'), prefixo.rfind('\\'))
        if sep_pos >= 0:
            subcaminho   = prefixo[:sep_pos + 1]      # inclui a barra, ex: 'models\\'
            parcial      = prefixo[sep_pos + 1:]
            alvo         = os.path.join(base, subcaminho)
        else:
            subcaminho   = ""
            parcial      = prefixo
            alvo         = base

        if not os.path.isdir(alvo):

            return []

        try:
            nomes = os.listdir(alvo)
        except OSError:

            return []

        parcial_l = parcial.lower()
        resultado = []
        for nome in sorted(nomes):
            if not nome.lower().startswith(parcial_l):
                continue
            if nome.startswith('.') and not parcial.startswith('.'):
                continue
            completo = os.path.join(alvo, nome)
            resultado.append(subcaminho + nome + ("\\" if os.path.isdir(completo) else ""))

        return resultado


    def _listar_pacotes_venv(self, prefixo: str) -> list:
        """Módulos importáveis: pacotes do .venv do projeto + stdlib do processo hen."""
        prefixo_l = prefixo.lower()
        nomes = set()

        base = self.project_path
        if base:
            if IS_WINDOWS:
                site_pkgs = os.path.join(base, ".venv", "Lib", "site-packages")
            else:
                site_pkgs = os.path.join(base, ".venv", "lib")
            if IS_WINDOWS and os.path.isdir(site_pkgs):
                for nome in os.listdir(site_pkgs):
                    if nome.endswith((".dist-info", ".egg-info", ".egg-link")) or nome.startswith("_"):
                        continue
                    nomes.add(nome[:-3] if nome.endswith(".py") else nome)
            elif not IS_WINDOWS and os.path.isdir(site_pkgs):
                for pyver in os.listdir(site_pkgs):
                    sp = os.path.join(site_pkgs, pyver, "site-packages")
                    if os.path.isdir(sp):
                        for nome in os.listdir(sp):
                            if nome.endswith((".dist-info", ".egg-info", ".egg-link")) or nome.startswith("_"):
                                continue
                            nomes.add(nome[:-3] if nome.endswith(".py") else nome)

        import sys as _sys
        nomes.update(getattr(_sys, "stdlib_module_names", ()))

        return sorted(n for n in nomes if n and not n.startswith("_") and n.lower().startswith(prefixo_l))


    def _tratar_tab(self) -> None:
        """
        Autocomplete básico do terminal: Tab completa/cicla entre candidatos.
        Contexto 'import X' / 'from X' → sugere pacotes do .venv + stdlib.
        Caso contrário → sugere arquivos/pastas do diretório atual do terminal.
        """
        if not self._cursor_no_fim_da_linha():

            return

        if self._tab_ciclando and self._tab_matches:
            self._tab_idx = (self._tab_idx + 1) % len(self._tab_matches)
            self._substituir_prefixo(self._tab_matches[self._tab_idx])
            QToolTip.hideText()

            return

        linha, prefixo, pos_ini = self._prefixo_atual()
        if not prefixo:

            return

        if self._RE_IMPORT_CTX.match(linha):
            candidatos = self._listar_pacotes_venv(prefixo)
        else:
            candidatos = self._listar_arquivos_cwd(prefixo)

        if not candidatos:

            return

        self._tab_ini      = pos_ini
        self._tab_matches  = candidatos
        self._tab_idx      = 0
        self._tab_ciclando = len(candidatos) > 1
        self._substituir_prefixo(candidatos[0])
        QToolTip.hideText()


    def _substituir_prefixo(self, texto: str) -> None:
        """Substitui o trecho [self._tab_ini, fim_da_linha_de_input] pelo candidato escolhido."""
        cursor = self.console.textCursor()
        cursor.setPosition(self._tab_ini)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(self._cor_brilhante))
        cursor.setCharFormat(fmt)
        cursor.insertText(texto)
        self._tab_fim = cursor.position()
        self.console.setTextCursor(cursor)


    def _atualizar_dica_autocomplete(self) -> None:
        """
        Tooltip leve (sem popup) que mostra os candidatos de Tab enquanto o
        usuário digita — não altera o texto, só avisa o que Tab faria.
        """
        if self._tab_ciclando:
            # já estamos em ciclo de Tab; o texto mostra a escolha atual

            return

        if not self._cursor_no_fim_da_linha():
            QToolTip.hideText()

            return

        linha, prefixo, _ = self._prefixo_atual()
        if not prefixo:
            QToolTip.hideText()

            return

        if self._RE_IMPORT_CTX.match(linha):
            candidatos = self._listar_pacotes_venv(prefixo)
        else:
            candidatos = self._listar_arquivos_cwd(prefixo)

        if not candidatos:
            QToolTip.hideText()

            return

        MOSTRAR = 8
        texto_dica = "  ".join(candidatos[:MOSTRAR])
        if len(candidatos) > MOSTRAR:
            texto_dica += f"  … (+{len(candidatos) - MOSTRAR})"
        rect = self.console.cursorRect()
        pos  = self.console.viewport().mapToGlobal(rect.bottomLeft())
        QToolTip.showText(pos, f"Tab  →  {texto_dica}", self.console)


    def _set_input(self, texto: str):
        cursor = self.console.textCursor()
        cursor.setPosition(self._input_start)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.insertText(texto)
        self.console.setTextCursor(cursor)


    def _insert_char(self, ch: str):
        """Insere caractere digitado usando a cor brilhante do tema."""
        cursor = self.console.textCursor()
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(self._cor_brilhante))
        # sem setBackground: herda o fundo do widget
        cursor.setCharFormat(fmt)
        cursor.insertText(ch)
        self.console.setTextCursor(cursor)


    def _toggle_busca(self):
        visivel = not self._barra_busca.isVisible()
        self._barra_busca.setVisible(visivel)
        if visivel:
            self._input_busca.setFocus()
            self._input_busca.selectAll()
        else:
            self.console.setFocus()


    def _buscar_proximo(self):
        self._buscar_no_terminal(False)


    def _buscar_anterior(self):
        self._buscar_no_terminal(True)


    def _buscar_no_terminal(self, backward: bool):
        from PySide6.QtGui import QTextDocument
        termo = self._input_busca.text()
        if not termo:
            self._lbl_busca_info.setText("")

            return

        flags = QTextDocument.FindFlag(0)
        if backward:
            flags |= QTextDocument.FindBackward
        found = self.console.find(termo, flags)
        if not found:
            # wrap-around: se for frente vai ao Start; se for trás vai ao End
            cur = self.console.textCursor()
            cur.movePosition(QTextCursor.Start if not backward else QTextCursor.End)
            self.console.setTextCursor(cur)
            found = self.console.find(termo, flags)
        self._lbl_busca_info.setText("" if found else "não encontrado")


