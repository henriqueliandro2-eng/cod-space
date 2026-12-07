"""Aba de configuração e abertura do builder de executáveis do projeto."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QThread
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
    QWidget,
)

from _MOTORES_.EXECUTAVEL.config import (
    copiar_config_local_para_release,
    garantir_config_release,
    ler_config_release_se_existir,
    ler_config_executavel_se_existir,
    ler_versao_projeto,
    nome_repo_externo_valido,
    obter_pasta_repo_externo,
    salvar_config_executavel,
    salvar_config_release,
    slug_repo_externo,
)
from _MOTORES_.EXECUTAVEL.gitignore import (
    GitIgnore,
    carregar_conteudo_gitignore,
    salvar_conteudo_gitignore,
)
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from LOG_.log import log
from _NUCLEO_.contratos import CapabilityUnavailable

_ARQ = "painel_executavel.py"


def configurar_campo_versao(campo) -> None:
    """Mantém o campo de versão somente leitura e sincronizado com VERSION."""
    campo.setReadOnly(True)
    campo.setToolTip(
        "Sincronizado automaticamente com o arquivo VERSION do projeto"
    )
    campo.setMinimumHeight(30)


class PainelExecutavel(QWidget):
    abrir_executavel_config = Signal(str)

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self._host = host
        self._projeto: str | None = host.project_path
        self._modo = "executavel"
        self._thread_escopos_release: _VerificarEscoposReleaseThread | None = None
        self._sincronizando_campos = False
        self._repo_externo_automatico = True
        self._construir()
        from CONFIGURA_.gerenciador_configurar import config_global
        config_global().aplicar_no_executavel(self)
        self.atualizar_tema()

    def _construir(self):
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(12, 10, 12, 10)
        raiz.setSpacing(9)

        titulo = QLabel("CRIAR EXECUTÁVEL")
        titulo.setStyleSheet("font-weight: bold; font-size: 12px;")
        raiz.addWidget(titulo)
        descricao = QLabel(
            "Configure o projeto ativo. O build procura PyInstaller na .venv do "
            "projeto e na _venv_hen_ compartilhada; só instala na .venv do projeto "
            "se não estiver em nenhuma. "
            "A publicação gera o workflow para o GitHub Actions."
        )
        descricao.setWordWrap(True)
        descricao.setStyleSheet("font-size: 10px;")
        raiz.addWidget(descricao)

        form = QFormLayout()
        form.setContentsMargins(0, 4, 0, 0)
        form.setSpacing(8)
        self._nome = QLineEdit()
        self._nome.setPlaceholderText("Nome do executável")
        self._versao = QLineEdit()
        self._versao.setPlaceholderText("0.1.0")
        configurar_campo_versao(self._versao)
        self._entrada = QLineEdit()
        self._entrada.setPlaceholderText("main.py")
        self._icone = QLineEdit()
        self._icone.setPlaceholderText("Opcional; caminho relativo ao projeto")
        for campo in (self._nome, self._versao, self._entrada, self._icone):
            campo.setMinimumHeight(30)
        self._nome.textChanged.connect(self._ao_alterar_nome)
        self._gitignore_status = QLabel("—")
        form.addRow("Nome:", self._nome)
        form.addRow("Versão:", self._versao)
        form.addRow("Arquivo inicial:", self._linha_com_botao(
            self._entrada, "Escolher…", self._escolher_entrada
        ))
        form.addRow("Ícone:", self._linha_com_botao(
            self._icone, "Escolher…", self._escolher_icone
        ))
        self._linha_gitignore = self._linha_com_botao(
            self._gitignore_status, "Editar…", self._editar_gitignore
        )
        form.addRow("Git Ignore:", self._linha_gitignore)
        raiz.addLayout(form)

        self._chk_release_externo = QCheckBox(
            "Release externo (repositório público separado)"
        )
        self._chk_release_externo.setToolTip(
            "Compila no repositório privado e publica o executável em um "
            "repositório público separado."
        )
        self._repo_externo = QLineEdit()
        self._repo_externo.setPlaceholderText("Nome exato do repositório público")
        self._pasta_repo_externo = QLabel("")
        self._pasta_repo_externo.setWordWrap(True)
        self._pasta_repo_externo.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._chk_release_externo.toggled.connect(
            self._ao_alterar_release_externo
        )
        self._repo_externo.textChanged.connect(
            self._ao_alterar_repo_externo
        )
        self._linha_repo_externo = QWidget()
        repo_layout = QHBoxLayout(self._linha_repo_externo)
        repo_layout.setContentsMargins(0, 0, 0, 0)
        repo_layout.addWidget(self._repo_externo)
        self._linha_pasta_repo_externo = QWidget()
        pasta_layout = QVBoxLayout(self._linha_pasta_repo_externo)
        pasta_layout.setContentsMargins(0, 0, 0, 0)
        pasta_layout.addWidget(QLabel("Pasta local irmã:"))
        pasta_layout.addWidget(self._pasta_repo_externo)
        raiz.addWidget(self._chk_release_externo)
        raiz.addWidget(self._linha_repo_externo)
        raiz.addWidget(self._linha_pasta_repo_externo)

        self._status = QLabel("Abra ou crie um projeto para configurar o executável.")
        self._status.setWordWrap(True)
        self._status.setStyleSheet("font-size: 10px;")
        raiz.addWidget(self._status)

        botoes = QHBoxLayout()
        self._btn_local = QPushButton("Executável local")
        self._btn_release = QPushButton("Release no GitHub")
        self._btn_local.setIcon(icone_tema("mdi.package-variant-closed"))
        self._btn_release.setIcon(icone_tema("mdi.github"))
        self._btn_local.clicked.connect(lambda: self._abrir_painel("executavel"))
        self._btn_release.clicked.connect(lambda: self._abrir_painel("release"))
        self._btn_atualizar = QPushButton("↻ Atualizar")
        self._btn_atualizar.setToolTip(
            "Sincroniza os dados com VERSION e recarrega o painel do projeto."
        )
        self._btn_atualizar.clicked.connect(
            lambda: self.sincronizar_configuracao(abrir_explorer=True)
        )
        self._btn_atualizar.setMinimumHeight(30)
        botoes.addWidget(self._btn_local)
        botoes.addWidget(self._btn_release)
        botoes.addWidget(self._btn_atualizar)
        raiz.addLayout(botoes)
        raiz.addStretch(1)
        self._atualizar_campos_release_externo()

    @staticmethod
    def _linha_com_botao(campo, texto, callback):
        linha = QWidget()
        layout = QHBoxLayout(linha)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(campo, 1)
        botao = QPushButton(texto)
        botao.clicked.connect(callback)
        layout.addWidget(botao)
        return linha

    def set_projeto(self, caminho: str):
        self._projeto = str(Path(caminho).resolve()) if caminho else None
        if not self._projeto or not Path(self._projeto).is_dir():
            self._limpar()
            self._status.setText("Abra ou crie um projeto para configurar o executável.")
            self._habilitar(False)
            return
        self._carregar_config_basica(self._modo)
        existe_config = (
            Path(self._projeto, ".hen", "release", "release.json").is_file()
            if self._modo == "release"
            else Path(self._projeto, ".hen", "executavel", "executavel.json").is_file()
        )
        if existe_config and not self.sincronizar_configuracao():
            log.aviso(
                _ARQ,
                "set_projeto",
                "configuração existente não pôde ser sincronizada",
            )
        self._atualizar_status_gitignore()
        self._status.setText(f"Projeto: {self._projeto}")
        self._habilitar(True)

    def _carregar_config_basica(self, modo: str) -> dict:
        if not self._projeto:
            return {}
        if modo == "release":
            dados = garantir_config_release(self._projeto)
        else:
            dados = ler_config_executavel_se_existir(self._projeto)
        self._sincronizando_campos = True
        self._nome.setText(str(dados.get("nome", "")))
        self._versao.setText(ler_versao_projeto(self._projeto))
        self._entrada.setText(str(dados.get("ponto_entrada", "main.py")))
        self._icone.setText(str(dados.get("icone", "")))
        bloqueado = self._chk_release_externo.blockSignals(True)
        self._chk_release_externo.setChecked(
            bool(dados.get("release_externo", False))
        )
        self._chk_release_externo.blockSignals(bloqueado)
        self._repo_externo.setText(str(dados.get("repo_externo", "")))
        repo_atual = self._repo_externo.text().strip()
        self._repo_externo_automatico = (
            not repo_atual
            or repo_atual.casefold()
            == slug_repo_externo(self._nome.text()).casefold()
        )
        self._sincronizando_campos = False
        if self._repo_externo_automatico and self._chk_release_externo.isChecked():
            self._definir_repo_externo_automatico()
        self._atualizar_campos_release_externo()
        return dados

    def _limpar(self):
        for campo in (self._nome, self._versao, self._entrada, self._icone):
            campo.clear()
        self._chk_release_externo.setChecked(False)
        self._repo_externo.clear()
        self._atualizar_campos_release_externo()
        self._gitignore_status.setText("—")
        self._gitignore_status.setToolTip("")

    def _habilitar(self, habilitado: bool):
        for campo in (self._nome, self._versao, self._entrada, self._icone,
                      self._linha_gitignore, self._btn_local, self._btn_release,
                      self._btn_atualizar, self._chk_release_externo,
                      self._repo_externo):
            campo.setEnabled(habilitado)

    def _definir_repo_externo_automatico(self) -> None:
        slug = slug_repo_externo(self._nome.text())
        bloqueado = self._repo_externo.blockSignals(True)
        self._repo_externo.setText(slug)
        self._repo_externo.blockSignals(bloqueado)
        self._repo_externo_automatico = True
        self._atualizar_caminho_release_externo()

    def _ao_alterar_nome(self, _texto: str) -> None:
        if self._sincronizando_campos:
            return
        if self._chk_release_externo.isChecked() and self._repo_externo_automatico:
            self._definir_repo_externo_automatico()

    def _ao_alterar_repo_externo(self, _texto: str = "") -> None:
        if self._sincronizando_campos:
            self._atualizar_caminho_release_externo()
            return
        self._repo_externo_automatico = (
            not self._repo_externo.text().strip()
            or self._repo_externo.text().strip().casefold()
            == slug_repo_externo(self._nome.text()).casefold()
        )
        self._atualizar_caminho_release_externo()

    def _atualizar_caminho_release_externo(self, _texto: str = "") -> None:
        caminho = (
            obter_pasta_repo_externo(self._projeto, self._repo_externo.text())
            if self._projeto else ""
        )
        self._pasta_repo_externo.setText(caminho or "Informe um nome válido.")

    def _atualizar_campos_release_externo(self, _marcado: bool = False) -> None:
        mostrar = self._modo == "release"
        self._chk_release_externo.setVisible(mostrar)
        campos_visiveis = mostrar and self._chk_release_externo.isChecked()
        self._linha_repo_externo.setVisible(campos_visiveis)
        self._linha_pasta_repo_externo.setVisible(campos_visiveis)
        self._atualizar_caminho_release_externo()

    def _ao_alterar_release_externo(self, marcado: bool) -> None:
        if marcado and self._repo_externo_automatico:
            self._definir_repo_externo_automatico()
        self._atualizar_campos_release_externo(marcado)
        if not marcado or self._thread_escopos_release is not None:
            return

        self._chk_release_externo.setEnabled(False)
        worker = _VerificarEscoposReleaseThread(self._host, self)
        self._thread_escopos_release = worker
        worker.resultado.connect(self._ao_verificar_escopos_release)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _ao_verificar_escopos_release(self, resultado) -> None:
        self._thread_escopos_release = None
        self._chk_release_externo.setEnabled(bool(self._projeto))
        if self._modo != "release" or not self._chk_release_externo.isChecked():
            return
        if isinstance(resultado, CapabilityUnavailable):
            self._desmarcar_release_externo()
            QMessageBox.warning(
                self,
                "Não foi possível validar o token",
                resultado.message,
            )
            return
        ausentes = sorted({
            str(escopo).strip()
            for escopo in (resultado or [])
            if str(escopo).strip()
        })
        if ausentes:
            self._desmarcar_release_externo()
            self._mostrar_guia_escopos(ausentes)

    def _desmarcar_release_externo(self) -> None:
        bloqueado = self._chk_release_externo.blockSignals(True)
        self._chk_release_externo.setChecked(False)
        self._chk_release_externo.blockSignals(bloqueado)
        self._atualizar_campos_release_externo()

    def _mostrar_guia_escopos(self, ausentes: list[str]) -> None:
        from COMPARTILHADO_.UTILITARIOS.guia_token_github import (
            mostrar_guia_token_github,
        )

        abrir_conta = getattr(self._host, "open_github_account", None)
        mostrar_guia_token_github(
            parent=self,
            escopos_ausentes=ausentes,
            abrir_conta=abrir_conta if callable(abrir_conta) else None,
        )

    def _atualizar_status_gitignore(self):
        if not self._projeto:
            self._gitignore_status.setText("—")
            self._gitignore_status.setToolTip("")
            return
        caminho = Path(self._projeto) / ".gitignore"
        self._gitignore_status.setToolTip(str(caminho))
        try:
            if not caminho.is_file():
                self._gitignore_status.setText("não existe")
                return
            regras = GitIgnore(carregar_conteudo_gitignore(self._projeto))
            quantidade = regras.rule_count
            self._gitignore_status.setText(
                f"{quantidade} regra(s)" if quantidade else "sem regras"
            )
        except OSError as exc:
            self._gitignore_status.setText("erro ao ler")
            log.erro(_ARQ, "_atualizar_status_gitignore", str(exc))

    def _editar_gitignore(self):
        if not self._projeto:
            return
        try:
            conteudo = carregar_conteudo_gitignore(self._projeto)
        except OSError as exc:
            QMessageBox.critical(
                self, "Erro ao abrir .gitignore",
                f"Não foi possível ler o arquivo do projeto:\n{exc}",
            )
            return

        dialogo = QDialog(self)
        dialogo.setWindowTitle("Editar .gitignore do projeto")
        dialogo.setMinimumSize(520, 380)
        layout = QVBoxLayout(dialogo)
        explicacao = QLabel(
            "Um padrão por linha. As regras são aplicadas na auto-detecção e aos "
            "arquivos de dados incluídos no executável. Imports Python usados pelo "
            "código continuam sendo analisados pelo PyInstaller."
        )
        explicacao.setWordWrap(True)
        layout.addWidget(explicacao)
        editor = QPlainTextEdit(dialogo)
        editor.setPlaceholderText("# Exemplo: *.log, build/ ou pasta/arquivo.json")
        editor.setPlainText(conteudo)
        layout.addWidget(editor, 1)

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=dialogo,
        )
        botoes.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        botoes.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        botoes.accepted.connect(dialogo.accept)
        botoes.rejected.connect(dialogo.reject)
        layout.addWidget(botoes)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            salvar_conteudo_gitignore(self._projeto, editor.toPlainText())
        except OSError as exc:
            log.erro(_ARQ, "_editar_gitignore", str(exc))
            QMessageBox.critical(
                self, "Erro ao salvar .gitignore",
                f"Não foi possível salvar o arquivo do projeto:\n{exc}",
            )
            return
        self._atualizar_status_gitignore()
        log.ok(_ARQ, "_editar_gitignore", f".gitignore salvo em {self._projeto}")

    def _escolher_entrada(self):
        if not self._projeto:
            return
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Escolher arquivo inicial", self._projeto, "Arquivos Python (*.py)"
        )
        if caminho:
            self._entrada.setText(self._relativo(caminho))

    def _escolher_icone(self):
        if not self._projeto:
            return
        caminho, _ = QFileDialog.getOpenFileName(
            self, "Escolher ícone", self._projeto,
            "Ícones (*.ico *.png *.icns);;Todos os arquivos (*)",
        )
        if caminho:
            self._icone.setText(self._relativo(caminho))

    def _relativo(self, caminho: str) -> str:
        try:
            return Path(caminho).resolve().relative_to(Path(self._projeto).resolve()).as_posix()
        except ValueError:
            return caminho

    def _abrir_painel(self, modo: str):
        if not self._projeto or not Path(self._projeto).is_dir():
            QMessageBox.warning(self, "Projeto não selecionado", "Abra um projeto primeiro.")
            return

        mudou = modo != self._modo
        if mudou and not self.sincronizar_configuracao():
            return
        self._modo = modo
        if mudou:
            self._carregar_config_basica(modo)
        self._atualizar_campos_release_externo()
        if not self.sincronizar_configuracao():
            return
        self.abrir_executavel_config.emit(modo)

    def sincronizar_configuracao(self, *, abrir_explorer: bool = False) -> bool:
        """Persiste os campos básicos com VERSION como fonte canônica."""
        if not self._projeto or not Path(self._projeto).is_dir():
            self._status.setText("Abra ou crie um projeto para atualizar os dados.")
            return False

        versao = ler_versao_projeto(self._projeto)
        self._versao.setText(versao)
        nome = self._nome.text().strip()
        if self._chk_release_externo.isChecked() and self._repo_externo_automatico:
            self._definir_repo_externo_automatico()

        repo = self._repo_externo.text().strip()

        if self._modo == "release":
            dados = garantir_config_release(self._projeto)
        else:
            dados = ler_config_executavel_se_existir(self._projeto)
        dados.update({
            "nome": nome,
            "versao": versao,
            "ponto_entrada": self._entrada.text().strip() or "main.py",
            "icone": self._icone.text().strip(),
            "release_externo": self._chk_release_externo.isChecked(),
            "repo_externo": repo,
            "pasta_repo_externo": obter_pasta_repo_externo(
                self._projeto, repo
            ),
            "modo": self._modo,
        })
        try:
            if self._modo == "release":
                salvar_config_release(self._projeto, dados)
            else:
                salvar_config_executavel(self._projeto, dados)
        except (OSError, TypeError, ValueError) as exc:
            log.erro(_ARQ, "sincronizar_configuracao", str(exc))
            self._status.setText(f"Falha ao atualizar a configuração: {exc}")
            return False

        self._atualizar_campos_release_externo()
        self._atualizar_status_gitignore()
        self._status.setText(f"Dados atualizados: {self._projeto}")
        if abrir_explorer:
            self.abrir_executavel_config.emit(self._modo)
        return True

    def obter_configuracao(self, modo: str) -> dict | None:
        """Valida e lê os campos básicos sem gravar o JSON."""
        if not self._projeto or not Path(self._projeto).is_dir():
            QMessageBox.warning(self, "Projeto não selecionado", "Abra um projeto primeiro.")
            return None
        if modo in {"executavel", "release"} and modo != self._modo:
            self._modo = modo
            self._carregar_config_basica(modo)

        nome = self._nome.text().strip()
        versao = ler_versao_projeto(self._projeto)
        self._versao.setText(versao)
        entrada = self._entrada.text().strip()
        icone = self._icone.text().strip()
        release_externo = self._chk_release_externo.isChecked()
        repo_externo = self._repo_externo.text().strip()
        if release_externo and self._repo_externo_automatico:
            repo_externo = slug_repo_externo(nome)
            self._repo_externo.setText(repo_externo)
        if not nome or not re.fullmatch(r"[A-Za-z0-9_. -]+", nome) or nome in {".", ".."}:
            QMessageBox.warning(
                self, "Nome inválido",
                "Use letras, números, espaços, ponto, hífen ou sublinhado no nome.",
            )
            return None
        if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", versao):
            QMessageBox.warning(self, "Versão inválida", "Informe a versão no formato 1.2.3.")
            return None
        if not entrada:
            QMessageBox.warning(self, "Arquivo inicial obrigatório", "Escolha o arquivo .py inicial.")
            return None
        raiz = Path(self._projeto).resolve()
        arquivo_entrada = (raiz / entrada).resolve()
        try:
            arquivo_entrada.relative_to(raiz)
        except ValueError:
            QMessageBox.warning(self, "Caminho inválido", "O arquivo inicial deve estar no projeto.")
            return None
        if not arquivo_entrada.is_file() or arquivo_entrada.suffix.lower() != ".py":
            QMessageBox.warning(self, "Arquivo inválido", "O arquivo inicial precisa existir e ser .py.")
            return None
        if icone:
            arquivo_icone = (raiz / icone).resolve()
            try:
                arquivo_icone.relative_to(raiz)
            except ValueError:
                QMessageBox.warning(self, "Caminho inválido", "O ícone deve estar dentro do projeto.")
                return None
            if not arquivo_icone.is_file():
                QMessageBox.warning(self, "Ícone não encontrado", "O arquivo de ícone não existe.")
                return None
            icone = arquivo_icone.relative_to(raiz).as_posix()
        pasta_repo_externo = obter_pasta_repo_externo(raiz, repo_externo)
        if modo == "release" and release_externo and not nome_repo_externo_valido(
            repo_externo
        ):
            QMessageBox.warning(
                self,
                "Nome do repositório inválido",
                "Use de 1 a 100 letras, números, ponto, hífen ou sublinhado; "
                "o nome deve começar com letra ou número.",
            )
            return None

        return {
            "nome": nome,
            "versao": versao,
            "release_externo": release_externo,
            "repo_externo": repo_externo,
            "pasta_repo_externo": pasta_repo_externo,
            "ponto_entrada": arquivo_entrada.relative_to(raiz).as_posix(),
            "icone": icone,
            "modo": modo,
        }

    def resetar_config_release(self) -> None:
        """Limpa os campos visuais após remover a configuração remota."""
        if self._modo != "release":
            return
        for campo in (self._nome, self._entrada, self._icone):
            campo.clear()
        if self._projeto:
            self._versao.setText(ler_versao_projeto(self._projeto))
        self._chk_release_externo.setChecked(False)
        self._repo_externo.clear()
        self._atualizar_campos_release_externo()

    def atualizar_tema(self, tema: dict | None = None):
        cores = self._host.get_theme()
        if isinstance(cores, CapabilityUnavailable):
            log.aviso(_ARQ, "atualizar_tema", cores.message)
            return
        fundo = cores.get("interface.fundo_painel", "#15191f")
        texto = cores.get("interface.texto", "#d0d0d0")
        texto_fraco = cores.get("interface.texto_fraco", "#929aa5")
        borda = cores.get("interface.borda", "#343b45")
        entrada = cores.get("interface.inputs", fundo)
        hover = cores.get("interface.fundo_item_hover", "#263443")
        acento = cores.get(
            "interface.botao_run_fundo",
            cores.get("interface.botao_padrao_fundo", "#4ec994"),
        )
        acento_hover = cores.get("interface.botao_run_hover", "#6fae6f")
        texto_acento = cores.get("interface.botao_run_texto", "#07110c")
        self.setStyleSheet(
            f"QWidget {{ background: {fundo}; color: {texto}; }}"
            f"QLineEdit {{ background: {entrada}; color: {texto};"
            f" border: 1px solid {borda}; padding: 3px; }}"
            f"QLineEdit:focus {{ border-color: {acento}; }}"
            f"QLabel {{ color: {texto}; background: transparent; }}"
            f"QPushButton {{ background: {hover}; color: {texto};"
            f" border: 1px solid {borda}; padding: 4px 6px; }}"
            f"QPushButton:hover {{ background: {acento_hover}; }}"
            f"QCheckBox {{ color: {texto}; background: transparent; spacing: 6px; }}"
            f"QCheckBox:disabled {{ color: {texto_fraco}; }}"
            f"QCheckBox::indicator {{ width: 14px; height: 14px;"
            f" border: 1px solid {acento}; border-radius: 3px;"
            f" background: {entrada}; }}"
            f"QCheckBox::indicator:hover {{ border: 2px solid {acento_hover};"
            f" background: {hover}; }}"
            f"QCheckBox::indicator:checked {{ background: {acento};"
            f" border: 1px solid {acento}; }}"
            f"QCheckBox::indicator:checked:hover {{ background: {acento_hover};"
            f" border-color: {acento_hover}; }}"
        )
        cor_padrao = cores.get("interface.botao_padrao_fundo", hover)
        texto_padrao = cores.get("interface.botao_padrao_texto", texto)
        cor_ativo = cores.get("interface.fundo_item_selecionado", acento)
        for botao, ativo in (
            (self._btn_local, self._modo == "executavel"),
            (self._btn_release, self._modo == "release"),
            (self._btn_atualizar, False),
        ):
            fundo_botao = cor_ativo if ativo else cor_padrao
            botao.setStyleSheet(f"""
                QPushButton {{
                    background: {fundo_botao};
                    color: {texto_padrao};
                    border: 1px solid {borda};
                    border-radius: 3px;
                    padding: 4px 8px;
                }}
                QPushButton:hover {{ background: {hover}; }}
                QPushButton:disabled {{ color: {texto_fraco}; }}
            """)


class _VerificarEscoposReleaseThread(QThread):
    resultado = Signal(object)

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self._host = host

    def run(self) -> None:
        sessao = self._host.github_session_available()
        if isinstance(sessao, CapabilityUnavailable):
            self.resultado.emit(sessao)
            return
        if not sessao:
            self.resultado.emit(["repo", "workflow"])
            return
        resultado = self._host.github_missing_scopes(["repo", "workflow"])
        self.resultado.emit(resultado)
