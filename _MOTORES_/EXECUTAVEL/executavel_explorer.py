# 📁 _MOTORES_.TERMINAIS/executavel_explorer.py
"""
ExecutavelExplorer — painel visual para executavel.json por projeto.

Layout:
  ┌─ Cabeçalho ─────────────────────────────────────────────────────────┐
  │  Sincronizar projeto  |  Salvar  |  Criar executável              │
  ├──────────────────────────┬──────────────────────────────────────────┤
  │  requirements.txt        │  Formulário                               │
  │  (read-only)             │    BUILD:      Modo / onefile / console   │
  ├──────────────────────────┤    AUTO-GERADO: deps / add_data / hidden  │
  │  Árvore do projeto       │    DEPS EXTRAS: requirements_extra        │
  │  (read-only)             │    ARQUIVOS EXTRAS: arquivos_extra        │
  ├──────────────────────────┴──────────────────────────────────────────┤
  │  Terminal de build (oculto até clicar ▶ Criar exe)                  │
  └─────────────────────────────────────────────────────────────────────┘
  Nota: Nome / Versão / Ícone são gerenciados pelo PainelExecutavel (painel esquerdo).

Sincronização bidirecional via QFileSystemWatcher:
  explorer → JSON: botão Salvar
  JSON → explorer: watcher detecta mudança em disco → recarrega

Build pipeline (botão ▶ Criar exe):
  1. Salva formulário → JSON
  2. Procura PyInstaller na venv do projeto e na _venv_hen_ compartilhada
  3. Só instala pyinstaller e pyinstaller-versionfile na venv do projeto se
     PyInstaller não existir em nenhum dos ambientes
  4. GerarSpecThread: gera .spec + versionfile
  5. ProcessoThread: roda PyInstaller — output vai para o terminal embutido
"""

import json
import os
import re
import shutil
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QTimer, QFileSystemWatcher, QUrl
from PySide6.QtGui import QFont, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
from LOG_.log import log
from _MOTORES_.TRADUTOR import traduzir
from _MOTORES_.EXECUTAVEL.arvore import gerar_arvore, nome_modulo_da_pasta
from _MOTORES_.EXECUTAVEL.gitignore import GitIgnore
from _MOTORES_.EXECUTAVEL.config import (
    copiar_config_local_para_release,
    garantir_config_release,
    ler_config_executavel_se_existir,
    ler_config_release_se_existir,
    obter_arquivo_config,
    obter_arquivo_config_release,
    salvar_config_executavel,
    salvar_config_release,
)
from _MOTORES_.EXECUTAVEL.resource_policy import (
    LIMITE_RECURSO_BYTES,
    confirmar_inclusao_manual,
    tamanho_item_bytes,
)
from _NUCLEO_.contratos import CapabilityUnavailable

_ARQ = "executavel_explorer.py"


# ══════════════════════════════════════════════════════════════════════
# Utilitários de JSON
# ══════════════════════════════════════════════════════════════════════

def _carregar_json(caminho: str) -> dict:
    if not os.path.exists(caminho):
        return {}
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log.erro(_ARQ, "_carregar_json", str(e))
        return {}


def _ler_gitignore(raiz: str) -> GitIgnore:
    """Carrega as regras atuais do .gitignore da raiz do projeto."""
    return GitIgnore.from_project(raiz)



def _salvar_json(caminho: str, dados: dict) -> bool:
    try:
        os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
        tmp = caminho + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        try:
            os.replace(tmp, caminho)
        except OSError:
            # Fallback Windows: watcher pode travar o rename
            import shutil
            shutil.copy2(tmp, caminho)
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return True
    except Exception as e:
        log.erro(_ARQ, "_salvar_json", str(e))
        return False


# ══════════════════════════════════════════════════════════════════════
# Widget: lista editável de strings (requirements_extra)
# ══════════════════════════════════════════════════════════════════════

class _ListaStrings(QWidget):
    """Lista de strings com botões Adicionar / Remover."""

    def __init__(
        self,
        itens: list[str],
        placeholder: str = "",
        parent=None,
        pasta_raiz: str | None = None,
    ):
        super().__init__(parent)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(3)
        self._linhas: list[QWidget] = []
        self._placeholder = placeholder
        self._pasta_raiz = Path(pasta_raiz).resolve() if pasta_raiz else None
        for item in itens:
            self._adicionar_linha(item)
        btn_add = QPushButton("＋  Adicionar")
        btn_add.setFixedHeight(24)
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setStyleSheet(
            "QPushButton { background: transparent; color: #4ec994; border: none;"
            " font-size: 10px; text-align: left; padding-left: 2px; }"
            "QPushButton:hover { text-decoration: underline; }"
        )
        btn_add.clicked.connect(lambda: self._adicionar_linha(""))
        self._lay.addWidget(btn_add)

    def _adicionar_linha(self, texto: str = "") -> None:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        campo = QLineEdit(texto)
        campo.setFixedHeight(24)
        campo.setPlaceholderText(self._placeholder)
        lay.addWidget(campo, 1)
        if self._pasta_raiz is not None:
            btn_pasta = QPushButton()
            btn_pasta.setIcon(icone_tema("mdi.folder-search-outline"))
            btn_pasta.setFixedSize(24, 24)
            btn_pasta.setCursor(Qt.PointingHandCursor)
            btn_pasta.setToolTip(
                "Escolher uma pasta dentro da raiz e preencher o módulo"
            )
            btn_pasta.clicked.connect(
                lambda _checked=False, campo=campo:
                    self._selecionar_pasta_modulo(campo)
            )
            lay.addWidget(btn_pasta)
        btn_rem = QPushButton("✕")
        btn_rem.setFixedSize(22, 22)
        btn_rem.setCursor(Qt.PointingHandCursor)
        btn_rem.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #555; }"
            "QPushButton:hover { color: #e05252; }"
        )
        btn_rem.clicked.connect(lambda: self._remover_linha(row))
        lay.addWidget(btn_rem)
        insert_at = self._lay.count() - 1
        self._lay.insertWidget(insert_at, row)
        self._linhas.append(row)

    def _selecionar_pasta_modulo(self, campo: QLineEdit) -> None:
        if self._pasta_raiz is None or not self._pasta_raiz.is_dir():
            QMessageBox.warning(
                self,
                "Pasta do projeto indisponível",
                "Não foi possível localizar a raiz do projeto.",
            )
            return
        selecionada = QFileDialog.getExistingDirectory(
            self,
            "Selecionar pasta do módulo",
            str(self._pasta_raiz),
        )
        if not selecionada:
            return
        try:
            modulo = nome_modulo_da_pasta(selecionada, self._pasta_raiz)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Pasta não adicionada", str(exc))
            return
        if modulo.casefold() not in {
            valor.casefold() for valor in self.valores()
        }:
            campo.setText(modulo)

    def _remover_linha(self, row: QWidget) -> None:
        if row in self._linhas:
            self._linhas.remove(row)
        row.setParent(None)
        row.deleteLater()

    def valores(self) -> list[str]:
        resultado = []
        for row in self._linhas:
            le = row.findChild(QLineEdit)
            if le:
                v = le.text().strip()
                if v:
                    resultado.append(v)
        return resultado

    def set_valores(self, itens: list[str]) -> None:
        for row in list(self._linhas):
            row.setParent(None)
            row.deleteLater()
        self._linhas.clear()
        for item in itens:
            self._adicionar_linha(item)


# ══════════════════════════════════════════════════════════════════════
# Widget: lista editável de pares {origem, destino} (arquivos_extra)
# ══════════════════════════════════════════════════════════════════════

class _ListaPares(QWidget):
    """Lista de recursos extras com exceção explícita ao .gitignore."""

    def __init__(
        self,
        itens: list[dict],
        parent=None,
        pasta_raiz: str | None = None,
        modo: str = "executavel",
    ):
        super().__init__(parent)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self._linhas: list[QWidget] = []
        self._pasta_raiz = Path(pasta_raiz).resolve() if pasta_raiz else None
        self._modo = modo
        self._confirmados_manuais: set[str] = set()
        self._gitignore = (
            GitIgnore.from_project(self._pasta_raiz)
            if self._pasta_raiz is not None
            else GitIgnore()
        )
        for item in itens:
            self._adicionar_linha(
                item.get("origem", ""),
                item.get("destino", ""),
                bool(item.get("incluir_ignorados", False)),
            )
        btn_add = QPushButton("＋  Adicionar arquivo/pasta")
        btn_add.setFixedHeight(24)
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setStyleSheet(
            "QPushButton { background: transparent; color: #4ec994; border: none;"
            " font-size: 10px; text-align: left; padding-left: 2px; }"
            "QPushButton:hover { text-decoration: underline; }"
        )
        btn_add.clicked.connect(lambda: self._adicionar_linha("", ""))
        self._lay.addWidget(btn_add)

    def _adicionar_linha(
        self,
        origem: str = "",
        destino: str = "",
        incluir_ignorados: bool = False,
    ) -> None:
        row = QWidget()
        coluna = QVBoxLayout(row)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(2)
        linha = QWidget()
        lay = QHBoxLayout(linha)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        campo_origem = QLineEdit(origem)
        campo_origem.setFixedHeight(24)
        campo_origem.setPlaceholderText("Origem (ex: assets/logo.png)")
        campo_origem.setToolTip("Caminho relativo ao projeto (arquivo ou pasta)")
        btn_nav = QPushButton()
        btn_nav.setIcon(icone_tema("mdi.folder-search-outline"))
        btn_nav.setFixedSize(24, 24)
        btn_nav.setCursor(Qt.PointingHandCursor)
        btn_nav.setToolTip("Navegar para selecionar arquivo ou pasta de origem")
        btn_nav.setStyleSheet(
            "QPushButton { background: #16321a; border: 1px solid #3a6a3a; border-radius: 3px; }"
            "QPushButton:hover { background: #1e4523; border-color: #4ec994; }"
        )
        seta = QLabel("→")
        seta.setFixedWidth(14)
        seta.setAlignment(Qt.AlignCenter)
        seta.setStyleSheet("color: #555; font-size: 10px;")
        campo_destino = QLineEdit(destino)
        campo_destino.setFixedHeight(24)
        campo_destino.setPlaceholderText("Destino (ex: assets)")
        campo_destino.setToolTip("Pasta de destino dentro do bundle")
        btn_rem = QPushButton("✕")
        btn_rem.setFixedSize(22, 22)
        btn_rem.setCursor(Qt.PointingHandCursor)
        btn_rem.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #555; }"
            "QPushButton:hover { color: #e05252; }"
        )
        btn_rem.clicked.connect(lambda: self._remover_linha(row))
        lay.addWidget(campo_origem, 2)
        lay.addWidget(btn_nav)
        lay.addWidget(seta)
        lay.addWidget(campo_destino, 1)
        lay.addWidget(btn_rem)
        incluir_check = QCheckBox(
            "Incluir mesmo se ignorado pelo .gitignore (build local)"
        )
        incluir_check.setStyleSheet(
            "QCheckBox { color:#8a9a8a; font-size:9px; background:transparent; }"
        )
        incluir_check.setToolTip(
            "A exceção vale apenas para os dados deste executável. "
            "O .gitignore não será alterado e o item não será enviado ao GitHub."
        )
        incluir_check.setChecked(incluir_ignorados)
        incluir_check.toggled.connect(
            lambda checked, campo=campo_origem, check=incluir_check:
                self._ao_alterar_inclusao_ignorada(campo, check, checked)
        )
        campo_origem.textEdited.connect(
            lambda _texto, check=incluir_check:
                self._limpar_inclusao_ignorados(check)
        )
        campo_origem.textEdited.connect(
            lambda _texto: self._confirmados_manuais.clear()
        )
        coluna.addWidget(linha)
        coluna.addWidget(incluir_check)
        btn_nav.clicked.connect(
            lambda _checked=False, campo=campo_origem, check=incluir_check:
                self._navegar_origem(campo, check)
        )
        insert_at = self._lay.count() - 1
        self._lay.insertWidget(insert_at, row)
        self._linhas.append(row)

    def _caminho_relativo(self, valor: str) -> tuple[Path, str]:
        if self._pasta_raiz is None:
            raise ValueError("A raiz do projeto não está disponível.")
        origem = Path(valor).expanduser()
        if not origem.is_absolute():
            origem = self._pasta_raiz / origem
        origem = origem.resolve()
        try:
            relativo = origem.relative_to(self._pasta_raiz).as_posix()
        except ValueError as exc:
            raise ValueError(
                "Selecione um arquivo ou uma pasta dentro da raiz do projeto."
            ) from exc
        if not relativo or relativo == ".":
            raise ValueError("Selecione um item abaixo da raiz do projeto.")
        return origem, relativo

    def _validar_item_manual(
        self,
        relativo: str,
        origem: Path,
        check: QCheckBox | None = None,
        *,
        check_ignorado_confirmado: bool = True,
    ) -> bool:
        if self._pasta_raiz is not None:
            self._gitignore = GitIgnore.from_project(self._pasta_raiz)
        ignorado = self._gitignore.is_ignored(
            relativo,
            is_dir=origem.is_dir(),
        )
        ignorado_sem_consentimento = ignorado and not (
            check_ignorado_confirmado
            and check is not None
            and check.isChecked()
        )
        chave = relativo.casefold()

        def _confirmar(motivos: list[str], tamanho: int) -> bool:
            if chave in self._confirmados_manuais:
                return True
            detalhes = []
            if ignorado and ignorado_sem_consentimento:
                detalhes.append("está coberto pelo .gitignore ou Ignore Global")
            if tamanho > LIMITE_RECURSO_BYTES:
                detalhes.append(
                    f"ultrapassa {LIMITE_RECURSO_BYTES // (1024 * 1024)} MB"
                )
            tamanho_mb = tamanho / (1024 * 1024)
            medida = (
                f"mais de {LIMITE_RECURSO_BYTES // (1024 * 1024)} MB"
                if origem.is_dir() and tamanho > LIMITE_RECURSO_BYTES
                else f"{tamanho_mb:.1f} MB"
            )
            descritores = " e ".join(detalhes) or ", ".join(motivos)
            mensagem = (
                f"O item <b>{escape(relativo)}</b> {descritores} ({medida}). "
                "Deseja incluí-lo mesmo assim no bundle?"
            )
            if self._modo == "release":
                informativo = (
                    "A seleção será salva somente em .hen/release/release.json. "
                    "O item também precisa estar disponível no repositório para "
                    "que o GitHub Actions possa compilá-lo."
                )
            else:
                informativo = (
                    "A seleção será salva somente na configuração do executável "
                    "local. O .gitignore não será alterado nem enviado ao Git."
                )
            caixa = QMessageBox(self)
            caixa.setWindowTitle("Confirmar inclusão manual")
            caixa.setIcon(QMessageBox.Icon.Warning)
            caixa.setText(mensagem)
            caixa.setInformativeText(informativo)
            aceitar = caixa.addButton(
                "Sim, incluir mesmo assim",
                QMessageBox.ButtonRole.AcceptRole,
            )
            cancelar = caixa.addButton(
                "Cancelar",
                QMessageBox.ButtonRole.RejectRole,
            )
            caixa.setDefaultButton(cancelar)
            caixa.exec()
            aceito = caixa.clickedButton() is aceitar
            if aceito:
                self._confirmados_manuais.add(chave)
            return aceito

        incluir, _tamanho = confirmar_inclusao_manual(
            origem,
            ignorado=ignorado_sem_consentimento,
            confirmar=_confirmar,
        )
        if incluir and ignorado and check is not None:
            check.blockSignals(True)
            check.setChecked(True)
            check.blockSignals(False)
        elif incluir and check is not None and not ignorado:
            check.blockSignals(True)
            check.setChecked(False)
            check.blockSignals(False)
        return incluir

    def _limpar_inclusao_ignorados(self, check: QCheckBox) -> None:
        if check.isChecked():
            check.blockSignals(True)
            check.setChecked(False)
            check.blockSignals(False)

    def _ao_alterar_inclusao_ignorada(
        self,
        campo: QLineEdit,
        check: QCheckBox,
        marcado: bool,
    ) -> None:
        if not marcado or not campo.text().strip():
            return
        try:
            origem, relativo = self._caminho_relativo(campo.text())
        except (OSError, ValueError):
            QMessageBox.warning(
                self,
                "Origem inválida",
                "Escolha um caminho existente dentro da raiz do projeto.",
            )
            check.blockSignals(True)
            check.setChecked(False)
            check.blockSignals(False)
            return
        if not self._validar_item_manual(
            relativo,
            origem,
            check,
            check_ignorado_confirmado=False,
        ):
            check.blockSignals(True)
            check.setChecked(False)
            check.blockSignals(False)

    def _navegar_origem(self, campo: QLineEdit, check: QCheckBox) -> None:
        inicio = str(self._pasta_raiz) if self._pasta_raiz else ""
        caminho, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar arquivo de origem",
            inicio,
        )
        if not caminho:
            caminho = QFileDialog.getExistingDirectory(
                self,
                "Selecionar pasta de origem",
                inicio,
            )
        if caminho:
            try:
                origem, relativo = self._caminho_relativo(caminho)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Origem não adicionada", str(exc))
                return
            if not origem.exists():
                QMessageBox.warning(
                    self,
                    "Origem não adicionada",
                    "O arquivo ou pasta selecionado não existe mais.",
                )
                return
            self._confirmados_manuais.clear()
            check.blockSignals(True)
            check.setChecked(False)
            check.blockSignals(False)
            if not self._validar_item_manual(relativo, origem, check):
                return
            campo.setText(relativo)
            ignorado = self._gitignore.is_ignored(
                relativo,
                is_dir=origem.is_dir(),
            )
            check.blockSignals(True)
            check.setChecked(ignorado)
            check.blockSignals(False)

    def confirmar_itens_manuais(self) -> bool:
        """Confirma caminhos ignorados ou pesados digitados/carregados."""
        for row in self._linhas:
            campos = row.findChildren(QLineEdit)
            check = row.findChild(QCheckBox)
            if len(campos) < 2 or check is None:
                continue
            origem_texto = campos[0].text().strip()
            if not origem_texto:
                continue
            try:
                origem, relativo = self._caminho_relativo(origem_texto)
            except (OSError, ValueError):
                continue
            if not origem.exists():
                continue
            if not self._validar_item_manual(relativo, origem, check):
                return False
        return True

    def confirmar_ignorados(self) -> bool:
        """Compatibilidade com chamadas anteriores; valida todos os recursos."""
        return self.confirmar_itens_manuais()

    def _remover_linha(self, row: QWidget) -> None:
        if row in self._linhas:
            self._linhas.remove(row)
        row.setParent(None)
        row.deleteLater()

    def valores(self) -> list[dict]:
        resultado = []
        for row in self._linhas:
            campos = row.findChildren(QLineEdit)
            check = row.findChild(QCheckBox)
            if len(campos) >= 2:
                origem  = campos[0].text().strip()
                destino = campos[1].text().strip()
                if origem:
                    try:
                        _, origem = self._caminho_relativo(origem)
                    except (OSError, ValueError):
                        pass
                    resultado.append({
                        "origem": origem,
                        "destino": destino,
                        "incluir_ignorados": bool(check and check.isChecked()),
                    })
        return resultado

    def set_valores(self, itens: list[dict]) -> None:
        self._confirmados_manuais.clear()
        for row in list(self._linhas):
            row.setParent(None)
            row.deleteLater()
        self._linhas.clear()
        for item in itens:
            self._adicionar_linha(
                item.get("origem", ""),
                item.get("destino", ""),
                bool(item.get("incluir_ignorados", False)),
            )


# ══════════════════════════════════════════════════════════════════════
# Widget principal
# ══════════════════════════════════════════════════════════════════════

class ExecutavelExplorer(QWidget):
    """
    Painel visual para executavel.json — formulário + terminal de build embutido.

    Abre no terminal_tabs (painel inferior) quando o arquivo é ativado.
    Fluxo: editar campos → Salvar → ▶ Criar exe → terminal mostra output.
    """

    def __init__(
        self,
        caminho: str,
        host,
        parent=None,
        painel_executavel=None,
        projeto_path: str | None = None,
        modo: str | None = None,
    ):
        super().__init__(parent)
        self._caminho_local = str(Path(caminho).resolve())
        self._host            = host
        projeto_path = projeto_path or host.project_path or None
        if not projeto_path:
            try:
                projeto_path = str(Path(caminho).resolve().parents[2])
            except (IndexError, OSError):
                projeto_path = None
        self._project_path = (
            str(Path(projeto_path).resolve()) if projeto_path else None
        )
        self._modo: str = modo if modo in {"executavel", "release"} else "executavel"
        self._caminho = self._caminho_config_modo(self._modo)
        if self._modo == "release" and self._project_path:
            garantir_config_release(self._project_path)
        self._painel_executavel = painel_executavel
        self._salvando       = False
        self._ultimo_mtime   = 0.0
        self._config_auto: dict = {}   # campos auto-gerados preservados ao salvar
        self._rotulos_traducao: list[QLabel] = []
        from CONFIGURA_.gerenciador_configurar import config_global
        self._config_traducao = config_global()
        self._config_traducao.registrar_ouvinte_traducao(
            self._atualizar_rotulos_traducao
        )

        # threads de build
        self._thread_pip:  object | None = None
        self._thread_spec: object | None = None
        self._thread_pi:   object | None = None
        self._thread_release: object | None = None
        self._thread_auto_deteccao: object | None = None
        self._spec_cancelado = False
        self._operacao_em_andamento = False
        self._cursor_release_original = None
        self._cursor_release_definido = False
        self._python_venv_build: str | None = None
        self._python_pyinstaller_build: str | None = None
        self._config_build: dict | None = None

        # modo e arquivo de configuração são independentes entre Local e Release.
        self._url_repo_github: str | None = None
        self._lbl_titulo: QLabel | None = None

        # painéis de texto (coluna esquerda)
        self._txt_requirements: QPlainTextEdit | None = None
        self._txt_arvore:       QPlainTextEdit | None = None

        # widgets de formulário
        self._chk_onefile:   QCheckBox  | None = None
        self._chk_console:   QCheckBox  | None = None
        self._lista_reqs:         _ListaStrings | None = None
        self._lista_extras:       _ListaPares   | None = None
        self._lista_hidden:       _ListaStrings | None = None
        self._lista_collect_sub:  _ListaStrings | None = None

        # widgets de build
        self._btn_salvar:         QPushButton    | None = None
        self._btn_build:          QPushButton    | None = None
        self._btn_stop:           QPushButton    | None = None
        self._lbl_build_status:   QLabel         | None = None
        self._terminal_output:    QPlainTextEdit | None = None
        self._frame_terminal:     QWidget        | None = None
        self._btn_auto:           QPushButton    | None = None
        self._btn_limpar_release: QPushButton    | None = None
        self._lbl_aviso_tamanho_release: QLabel | None = None

        self._construir_ui()
        if self._project_path:
            self._sincronizar_versao_config()
        self._carregar()
        self._aplicar_tema()
        self._iniciar_watcher()

    def _caminho_config_modo(self, modo: str) -> str:
        raiz = self._project_path or self._host.project_path
        if not raiz:
            return self._caminho_local
        if modo == "release":
            return obter_arquivo_config_release(raiz)
        return obter_arquivo_config(raiz)

    def _atualizar_watcher_config(self) -> None:
        watcher = getattr(self, "_watcher", None)
        if watcher is None:
            return
        caminhos = watcher.files()
        if caminhos:
            watcher.removePaths(caminhos)
        if os.path.isfile(self._caminho):
            watcher.addPath(self._caminho)

    def set_projeto(self, caminho: str | None) -> None:
        """Atualiza a raiz ativa e recarrega a árvore sem iniciar detecções."""
        self._project_path = str(Path(caminho).resolve()) if caminho else None
        if self._project_path:
            self._caminho = self._caminho_config_modo(self._modo)
            if self._modo == "release":
                garantir_config_release(self._project_path)
            self._sincronizar_versao_config()
            self._atualizar_watcher_config()
            self._carregar()
        self._popular_paineis_esquerda()

    def set_modo(self, modo: str) -> None:
        """Seleciona o arquivo e fluxo próprio do modo local ou release."""
        if modo not in {"executavel", "release"}:
            raise ValueError(f"Modo de executável inválido: {modo!r}")
        mudou = modo != self._modo
        self._modo = modo
        self._caminho = self._caminho_config_modo(modo)
        if modo == "release" and self._project_path:
            garantir_config_release(self._project_path)
        if self._project_path:
            self._sincronizar_versao_config()
        if mudou:
            self._atualizar_watcher_config()
            self._carregar()
        self._atualizar_botao_principal()
        self._atualizar_botoes_link_github()

    def _sincronizar_versao_config(self, *, criar_config: bool = False) -> bool:
        """Atualiza VERSION no JSON sem criar o modo Local apenas por abri-lo."""
        raiz = self._project_path
        if not raiz or not Path(raiz).is_dir():
            return False

        if (
            self._modo == "executavel"
            and not os.path.isfile(self._caminho)
            and not criar_config
        ):
            return True

        painel = self._painel_executavel
        sincronizar_painel = getattr(
            painel, "sincronizar_configuracao", None
        )
        if (
            callable(sincronizar_painel)
            and getattr(painel, "_modo", self._modo) == self._modo
        ):
            return bool(sincronizar_painel())

        if self._modo == "release":
            dados = ler_config_release_se_existir(raiz)
            salvar_config_release(raiz, dados)
            return True

        dados = ler_config_executavel_se_existir(raiz)
        salvar_config_executavel(raiz, dados)
        return True

    def _atualizar_configuracao(self) -> None:
        """Sincroniza metadados e recarrega requisitos e árvore do projeto."""
        if not self._project_path or not Path(self._project_path).is_dir():
            self._notificar(
                "Abra um projeto válido antes de atualizar.",
                cor="#e05252",
                duracao=4000,
            )
            return

        if not self._sincronizar_versao_config(criar_config=True):
            self._notificar(
                "Não foi possível sincronizar os dados do projeto.",
                cor="#e05252",
                duracao=5000,
            )
            return
        self._atualizar_watcher_config()
        self._popular_paineis_esquerda(recalcular_arvore=True)
        self._ultimo_mtime = (
            os.path.getmtime(self._caminho)
            if os.path.isfile(self._caminho)
            else 0.0
        )
        self._notificar(
            "Dados sincronizados com VERSION; árvore e requirements atualizados.",
            cor="#4ec994",
            duracao=4000,
        )

    # ──────────────────────────────────────────────────────────────────
    # Watcher — JSON → explorer
    # ──────────────────────────────────────────────────────────────────

    def _iniciar_watcher(self) -> None:
        self._watcher = QFileSystemWatcher()
        if os.path.isfile(self._caminho):
            self._watcher.addPath(self._caminho)
        self._watcher.fileChanged.connect(self._ao_arquivo_alterado)
        self._timer_reload = QTimer()
        self._timer_reload.setSingleShot(True)
        self._timer_reload.setInterval(700)
        self._timer_reload.timeout.connect(self._recarregar_externo)

    def _ao_arquivo_alterado(self, _: str) -> None:
        if self._salvando:
            return
        if self._caminho not in self._watcher.files():
            self._watcher.addPath(self._caminho)
        self._timer_reload.start()

    def _recarregar_externo(self) -> None:
        if self._salvando:
            return
        self._carregar()
        self._notificar("↺  Recarregado (arquivo alterado no editor)", cor="#4a90d9", duracao=3000)

    def _recarregar_se_necessario(self) -> None:
        """Chamado por main_window ao focar a aba deste explorer."""
        try:
            mtime = os.path.getmtime(self._caminho) if os.path.isfile(self._caminho) else 0.0
        except OSError:
            return
        if mtime > self._ultimo_mtime + 0.5:
            self._carregar()

    # ──────────────────────────────────────────────────────────────────
    # UI estática
    # ──────────────────────────────────────────────────────────────────

    def _construir_ui(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        # ── Cabeçalho ─────────────────────────────────────────────────
        cab = QWidget()
        cab.setFixedHeight(36)
        lay_cab = QHBoxLayout(cab)
        lay_cab.setContentsMargins(12, 0, 10, 0)
        lay_cab.setSpacing(8)

        self._lbl_titulo = QLabel("⚙  executavel.json")
        self._lbl_titulo.setStyleSheet(
            "font-size:12px; font-weight:bold; font-family:Consolas; color:#e0e0e0;"
        )
        lay_cab.addWidget(self._lbl_titulo)
        lay_cab.addStretch()

        self._lbl_status = QLabel("")
        self._lbl_status.setStyleSheet("font-size:10px; color:#666;")
        lay_cab.addWidget(self._lbl_status)

        self._btn_auto = QPushButton("Sincronizar projeto")
        self._btn_auto.setFixedHeight(24)
        self._btn_auto.setToolTip(
            "Sincroniza arquivo inicial, ícone e flags do build local para o "
            "Release sem substituir nome, versão ou repositório externo já "
            "configurados; pede confirmação para substituir ajustes de build "
            "diferentes e depois detecta dependências e arquivos do projeto."
        )
        self._btn_auto.clicked.connect(self._sincronizar_projeto)
        lay_cab.addWidget(self._btn_auto)

        self._btn_limpar_release = QPushButton("Limpar Release")
        self._btn_limpar_release.setFixedHeight(24)
        self._btn_limpar_release.setToolTip(
            "Remove a configuração e os arquivos gerados do Release, "
            "após confirmação. A conta GitHub e o token não são alterados."
        )
        self._btn_limpar_release.clicked.connect(self._limpar_configuracao_release)
        self._btn_limpar_release.setVisible(False)
        lay_cab.addWidget(self._btn_limpar_release)

        self._btn_salvar = QPushButton("Salvar")
        self._btn_salvar.setFixedHeight(24)
        self._btn_salvar.clicked.connect(self._salvar)
        lay_cab.addWidget(self._btn_salvar)

        self._btn_build = QPushButton("▶  Criar executável")
        self._btn_build.setFixedHeight(24)
        self._btn_build.setToolTip(
            "Procura PyInstaller na .venv do projeto e na _venv_hen_ compartilhada.\n"
            "Só instala na .venv do projeto se não encontrar em nenhuma."
        )
        self._btn_build.clicked.connect(self._ao_clicar_principal)
        lay_cab.addWidget(self._btn_build)

        self._btn_stop = QPushButton("Parar")
        self._btn_stop.setFixedHeight(24)
        self._btn_stop.setEnabled(False)
        self._btn_stop.setToolTip(
            "Cancela processos do build. A preparação do .spec não é cancelável, "
            "mas roda em segundo plano e mostra o progresso."
        )
        self._btn_stop.clicked.connect(self._parar_build)
        lay_cab.addWidget(self._btn_stop)

        raiz.addWidget(cab)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setFixedHeight(1)
        raiz.addWidget(sep)

        # ── Splitter vertical: conteúdo (cima) + terminal (baixo) ─────────
        splitter_v = QSplitter(Qt.Vertical)
        splitter_v.setHandleWidth(4)
        splitter_v.setStyleSheet("QSplitter::handle { background: #1a3a1a; }")

        # ── Splitter horizontal: árvore | formulário | requirements ─────
        splitter_h = QSplitter(Qt.Horizontal)
        splitter_h.setHandleWidth(4)
        splitter_h.setStyleSheet("QSplitter::handle { background: #1a3a1a; }")

        # ── Coluna 1 (esquerda): Árvore do projeto ───────────────────────
        col_arvore = QWidget()
        lay_arv = QVBoxLayout(col_arvore)
        lay_arv.setContentsMargins(0, 0, 0, 0)
        lay_arv.setSpacing(0)

        lbl_arv_hdr = QLabel("  ÁRVORE DO PROJETO")
        lbl_arv_hdr.setFixedHeight(22)
        lbl_arv_hdr.setStyleSheet(
            "background:#0a1a0a; color:#4a7a4a; font-size:9px; font-weight:bold;"
            " letter-spacing:1px; border-bottom:1px solid #1a3a1a;"
        )
        lay_arv.addWidget(lbl_arv_hdr)

        self._txt_arvore = QPlainTextEdit()
        self._txt_arvore.setReadOnly(True)
        self._txt_arvore.setFont(QFont("Consolas", 8))
        self._txt_arvore.setPlaceholderText("Árvore do projeto")
        self._txt_arvore.setStyleSheet(
            "QPlainTextEdit { background: #050d05; color: #aaaaaa; border: none; padding: 4px; }"
        )
        lay_arv.addWidget(self._txt_arvore, 1)
        splitter_h.addWidget(col_arvore)

        # ── Coluna 2 (centro): Formulário scrollável ─────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._corpo = QWidget()
        self._lay_corpo = QVBoxLayout(self._corpo)
        self._lay_corpo.setContentsMargins(14, 12, 14, 20)
        self._lay_corpo.setSpacing(10)
        scroll.setWidget(self._corpo)
        splitter_h.addWidget(scroll)

        # ── Coluna 3 (direita): Requirements + status ────────────────────
        col_reqs = QWidget()
        lay_reqs = QVBoxLayout(col_reqs)
        lay_reqs.setContentsMargins(0, 0, 0, 0)
        lay_reqs.setSpacing(0)

        lbl_reqs_hdr = QLabel("  DEPENDÊNCIAS (pip freeze)")
        lbl_reqs_hdr.setFixedHeight(22)
        lbl_reqs_hdr.setStyleSheet(
            "background:#0a1a0a; color:#4a7a4a; font-size:9px; font-weight:bold;"
            " letter-spacing:1px; border-bottom:1px solid #1a3a1a;"
        )
        lay_reqs.addWidget(lbl_reqs_hdr)

        self._txt_requirements = QPlainTextEdit()
        self._txt_requirements.setReadOnly(True)
        self._txt_requirements.setFont(QFont("Consolas", 8))
        self._txt_requirements.setPlaceholderText(
            "requirements.txt ainda não gerado\n\n"
            "Clique em  Sincronizar projeto  para\n"
            "rodar pip freeze e preencher."
        )
        self._txt_requirements.setStyleSheet(
            "QPlainTextEdit { background: #050d05; color: #98c379; border: none; padding: 4px; }"
        )
        lay_reqs.addWidget(self._txt_requirements, 1)

        lbl_reqs_rodape = QLabel("  gerado por pip freeze da .venv")
        lbl_reqs_rodape.setFixedHeight(18)
        lbl_reqs_rodape.setStyleSheet(
            "font-size:8px; color:#2a4a2a; background:#050d05;"
            " border-top:1px solid #0a1f0a;"
        )
        lay_reqs.addWidget(lbl_reqs_rodape)
        splitter_h.addWidget(col_reqs)

        # proporção: árvore 200 | form 500 | requirements 220
        splitter_h.setSizes([200, 500, 220])

        splitter_v.addWidget(splitter_h)

        # Terminal de build (oculto inicialmente)
        self._frame_terminal = QWidget()
        self._frame_terminal.setVisible(False)
        lay_term = QVBoxLayout(self._frame_terminal)
        lay_term.setContentsMargins(0, 0, 0, 0)
        lay_term.setSpacing(0)

        term_header = QWidget()
        term_header.setFixedHeight(26)
        term_header.setStyleSheet("background: #0a1a0a; border-top: 1px solid #1a3a1a;")
        lay_th = QHBoxLayout(term_header)
        lay_th.setContentsMargins(10, 0, 6, 0)
        lay_th.setSpacing(8)
        self._lbl_build_status = QLabel("▶  Build")
        self._lbl_build_status.setStyleSheet(
            "font-size:10px; color:#888; font-family:Consolas; background:transparent;"
        )
        lay_th.addWidget(self._lbl_build_status)
        lay_th.addStretch()

        _estilo_btn_link = (
            "QPushButton { background:#0a1a0a; color:#6fae6f; border:1px solid #1a3a1a;"
            " padding:2px 8px; font-size:9px; border-radius:3px; }"
            "QPushButton:hover { background:#1a3a1a; color:#98e698; }"
            "QPushButton:disabled { color:#333; border-color:#1a1a1a; }"
        )
        self._btn_ver_actions = QPushButton("🔗 Ver Actions")
        self._btn_ver_actions.setFixedHeight(20)
        self._btn_ver_actions.setCursor(Qt.PointingHandCursor)
        self._btn_ver_actions.setStyleSheet(_estilo_btn_link)
        self._btn_ver_actions.setToolTip("Abre a aba Actions do repositório — onde o .exe está sendo fabricado.")
        self._btn_ver_actions.setVisible(False)
        self._btn_ver_actions.clicked.connect(
            lambda: self._abrir_link_github("actions")
        )
        lay_th.addWidget(self._btn_ver_actions)

        self._btn_ver_releases = QPushButton("📦 Ver Releases")
        self._btn_ver_releases.setFixedHeight(20)
        self._btn_ver_releases.setCursor(Qt.PointingHandCursor)
        self._btn_ver_releases.setStyleSheet(_estilo_btn_link)
        self._btn_ver_releases.setToolTip("Abre a aba Releases do repositório — onde fica o .exe pronto pra baixar/enviar.")
        self._btn_ver_releases.setVisible(False)
        self._btn_ver_releases.clicked.connect(
            lambda: self._abrir_link_github("releases")
        )
        lay_th.addWidget(self._btn_ver_releases)

        btn_fechar_term = QPushButton("✕")
        btn_fechar_term.setFixedSize(18, 18)
        btn_fechar_term.setCursor(Qt.PointingHandCursor)
        btn_fechar_term.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#444; font-size:10px; }"
            "QPushButton:hover { color:#e05252; }"
        )
        btn_fechar_term.setToolTip("Fechar terminal de build")
        btn_fechar_term.clicked.connect(
            lambda: self._frame_terminal.setVisible(False)
        )
        lay_th.addWidget(btn_fechar_term)
        lay_term.addWidget(term_header)

        self._terminal_output = QPlainTextEdit()
        self._terminal_output.setReadOnly(True)
        self._terminal_output.setFont(QFont("Consolas", 8))
        self._terminal_output.setStyleSheet(
            "QPlainTextEdit { background: #000000; color: #98c379; border: none;"
            " padding: 4px; }"
        )
        lay_term.addWidget(self._terminal_output, 1)
        splitter_v.addWidget(self._frame_terminal)

        # proporção inicial: conteúdo 400, terminal 150
        splitter_v.setSizes([400, 150])
        raiz.addWidget(splitter_v, 1)

        # Rodapé
        rodape = QLabel(
            "Revise os campos e clique em 'Salvar' antes de '▶ Criar executável'."
        )
        rodape.setFixedHeight(20)
        rodape.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        rodape.setStyleSheet("font-size:9px; color:#444; padding-right:8px;")
        raiz.addWidget(rodape)

    # ──────────────────────────────────────────────────────────────────
    # Construção dinâmica dos campos
    # ──────────────────────────────────────────────────────────────────

    def _limpar_corpo(self) -> None:
        self._rotulos_traducao.clear()
        while self._lay_corpo.count():
            item = self._lay_corpo.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._chk_onefile        = None
        self._chk_console        = None
        self._lista_reqs         = None
        self._lista_extras       = None
        self._lista_hidden       = None
        self._lista_collect_sub  = None

    def _construir_campos(self, dados: dict) -> None:
        self._limpar_corpo()

        # salva apenas os campos auto-gerados que NÃO são editáveis no formulário
        self._config_auto = {
            k: dados.get(k, [])
            for k in (
                "dependencias",
                "add_data",
                "collect_all",
                "extra_deps",
            )
        }

        # ── Build ──────────────────────────────────────────────────────
        self._lay_corpo.addWidget(self._bloco_titulo("BUILD"))

        row_chk = QWidget()
        lay_chk = QHBoxLayout(row_chk)
        lay_chk.setContentsMargins(0, 0, 0, 0)
        lay_chk.setSpacing(24)
        from CONFIGURA_.gerenciador_tema import tema_global
        from COMPARTILHADO_.UTILITARIOS.tema_widgets import (
            checkbox_stylesheet,
            paleta_widgets,
        )
        paleta = paleta_widgets(tema_global())
        _estilo_checkbox = checkbox_stylesheet(paleta)

        self._chk_onefile = QCheckBox("Um único arquivo (--onefile)")
        self._chk_onefile.setChecked(bool(dados.get("onefile", False)))
        self._chk_onefile.setStyleSheet(_estilo_checkbox)
        self._chk_onefile.setToolTip(
            "Marcado → --onefile (1 .exe, mais lento pra iniciar)\n"
            "Desmarcado → --onedir (pasta dist/<nome>/, mais rápido)\n"
            "Esta opção controla o build local; o release GitHub sempre gera 1 .exe."
        )
        self._chk_console = QCheckBox("Mostrar console")
        self._chk_console.setChecked(bool(dados.get("console", False)))
        self._chk_console.setStyleSheet(_estilo_checkbox)
        self._chk_console.setToolTip(
            "Marcado → janela do console visível (depuração)\n"
            "Desmarcado → sem console (app gráfico)"
        )
        lay_chk.addWidget(self._chk_onefile)
        lay_chk.addWidget(self._chk_console)
        lay_chk.addStretch()
        self._lay_corpo.addWidget(row_chk)

        self._lay_corpo.addWidget(self._separador())

        # ── AUTO-GERADO — só leitura (dependencias + add_data) ───────────
        self._lay_corpo.addWidget(self._bloco_titulo("AUTO-GERADO"))
        lbl_auto_info = QLabel(
            "Atualizado automaticamente por Sincronizar projeto."
        )
        lbl_auto_info.setStyleSheet("font-size:9px; color:#4a5a4a;")
        self._lay_corpo.addWidget(lbl_auto_info)

        for rotulo, chave in [
            ("Dependências:", "dependencias"),
            ("add_data:",     "add_data"),
        ]:
            itens = dados.get(chave, [])
            n     = len(itens)
            if n == 0:
                resumo = "—  nenhum (clique Sincronizar projeto)"
            elif chave == "add_data":
                origens = [i.get("origem", "?") if isinstance(i, dict) else str(i)
                           for i in itens[:3]]
                sufixo  = f"  (+{n-3} mais)" if n > 3 else ""
                resumo  = ",  ".join(origens) + sufixo
            else:
                nomes   = itens[:5]
                sufixo  = f"  (+{n-5} mais)" if n > 5 else ""
                resumo  = ",  ".join(str(x) for x in nomes) + sufixo

            lbl_val = QLabel(resumo)
            lbl_val.setStyleSheet("font-size:9px; color:#607060; font-family:Consolas;")
            lbl_val.setWordWrap(True)
            self._lay_corpo.addWidget(self._row_campo(rotulo, lbl_val))

        self._lay_corpo.addWidget(self._separador())

        # ── Hidden Imports (editável) ─────────────────────────────────
        self._lay_corpo.addWidget(self._bloco_titulo("HIDDEN IMPORTS"))
        lbl_hi_info = QLabel(
            "Módulos que o PyInstaller não detecta automaticamente.\n"
            "Preenchido por Sincronizar projeto — edite se precisar ajustar."
        )
        lbl_hi_info.setStyleSheet("font-size:9px; color:#555;")
        self._lay_corpo.addWidget(lbl_hi_info)
        self._lista_hidden = _ListaStrings(
            dados.get("hidden_imports", []),
            placeholder="Ex: PIL",
        )
        self._lay_corpo.addWidget(self._lista_hidden)

        self._lay_corpo.addWidget(self._separador())

        # ── Collect Submodules (editável) ─────────────────────────────
        self._lay_corpo.addWidget(self._bloco_titulo("COLLECT SUBMODULES"))
        lbl_cs_info = QLabel(
            "Aceita somente pacotes Python importáveis. Use o botão de pasta "
            "para preencher o caminho do módulo automaticamente.\n"
            "Pastas de recursos ou binários externos (por exemplo, FFMPEG/) "
            "devem ser adicionadas em ARQUIVOS / PASTAS EXTRAS."
        )
        lbl_cs_info.setStyleSheet("font-size:9px; color:#555;")
        self._lay_corpo.addWidget(lbl_cs_info)
        self._lista_collect_sub = _ListaStrings(
            dados.get("collect_submodules", []),
            placeholder="Ex: meu_pacote.subpacote",
            pasta_raiz=self._raiz_projeto(),
        )
        self._lay_corpo.addWidget(self._lista_collect_sub)

        self._lay_corpo.addWidget(self._separador())

        # ── Dependências extras (manual) ──────────────────────────────
        self._lay_corpo.addWidget(
            self._bloco_titulo(
                "REQUIREMENTS DO RELEASE"
                if self._modo == "release"
                else "DEPENDÊNCIAS EXTRAS"
            )
        )
        lbl_req_info = QLabel(
            (
                "Pacotes instalados no GitHub Actions a partir da configuração "
                "independente do Release."
                if self._modo == "release"
                else "Pacotes que o scanner de imports não detecta automaticamente\n"
                "(ex: plugins carregados dinamicamente, extensões do PySide6)."
            )
        )
        lbl_req_info.setStyleSheet("font-size:9px; color:#555;")
        self._lay_corpo.addWidget(lbl_req_info)
        requisitos_visiveis = (
            dados.get("requirements", [])
            if self._modo == "release"
            else dados.get("requirements_extra", [])
        )
        self._lista_reqs = _ListaStrings(
            requisitos_visiveis,
            placeholder=(
                "Ex: pacote==1.2.3"
                if self._modo == "release"
                else "Ex: sounddevice"
            ),
        )
        self._lay_corpo.addWidget(self._lista_reqs)

        self._lay_corpo.addWidget(self._separador())

        # ── Arquivos/Pastas extras (manual) ───────────────────────────
        self._lay_corpo.addWidget(self._bloco_titulo("ARQUIVOS / PASTAS EXTRAS"))
        lbl_ext_info = QLabel(
            "Arquivos não detectados por Sincronizar projeto que o app usa em runtime.\n"
            "Origem: caminho relativo ao projeto. Destino: pasta dentro do bundle."
        )
        lbl_ext_info.setStyleSheet("font-size:9px; color:#555;")
        self._lay_corpo.addWidget(lbl_ext_info)
        self._lista_extras = _ListaPares(
            dados.get("arquivos_extra", []),
            pasta_raiz=self._raiz_projeto(),
            modo=self._modo,
        )
        self._lay_corpo.addWidget(self._lista_extras)

        self._lay_corpo.addStretch()

    # ──────────────────────────────────────────────────────────────────
    # Helpers de UI
    # ──────────────────────────────────────────────────────────────────

    def _bloco_titulo(self, texto: str) -> QLabel:
        lbl = QLabel(traduzir(texto, contexto="EXECUTAVEL"))
        lbl.setProperty("_hen_texto_original", texto)
        self._rotulos_traducao.append(lbl)
        lbl.setStyleSheet(
            "font-size:9px; font-weight:700; color:#4a5a4a; letter-spacing:1.6px;"
        )
        return lbl

    def _atualizar_rotulos_traducao(self, _ativo: bool) -> None:
        atuais = []
        for rotulo in self._rotulos_traducao:
            try:
                texto = str(rotulo.property("_hen_texto_original") or "")
                rotulo.setText(traduzir(texto, contexto="EXECUTAVEL"))
                atuais.append(rotulo)
            except RuntimeError:
                continue
        self._rotulos_traducao[:] = atuais

    def _separador(self) -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.HLine)
        f.setFixedHeight(1)
        f.setStyleSheet("color:#1a3a1a;")
        return f

    def _row_campo(self, rotulo: str, widget: QWidget) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lbl = QLabel(rotulo)
        lbl.setFixedWidth(120)
        lbl.setStyleSheet("font-size:10px; color:#aaa;")
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(lbl)
        lay.addWidget(widget, 1)
        return row

    def _raiz_projeto(self) -> str:
        """Mantém o projeto da instância, recebido pelo contrato na criação."""
        if self._project_path:
            return os.path.abspath(self._project_path)
        return os.path.dirname(os.path.dirname(os.path.dirname(self._caminho)))

    def _url_repositorio_github(self) -> str | None:
        resultado = self._host.github_repository_url(self._raiz_projeto())
        if isinstance(resultado, CapabilityUnavailable):
            return None
        return resultado

    def _pasta_exe(self) -> str:
        """Pasta de artefatos do modo aberto (Local ou Release)."""
        return os.path.dirname(self._caminho)

    # ──────────────────────────────────────────────────────────────────
    # ──────────────────────────────────────────────────────────────────
    # Auto-detectar
    # ──────────────────────────────────────────────────────────────────

    def _auto_detectar(self) -> None:
        """Analisa o projeto em segundo plano para manter a interface responsiva."""
        raiz = self._raiz_projeto()
        if not os.path.isdir(raiz):
            self._notificar("✘ Raiz do projeto não encontrada.", cor="#e05252", duracao=4000)
            return
        thread_atual = self._thread_auto_deteccao
        if thread_atual is not None and thread_atual.isRunning():
            self._notificar(
                "A auto-detecção já está em andamento.",
                cor="#d9a441",
                duracao=3000,
            )
            return
        if self._btn_build and not self._btn_build.isEnabled():
            self._notificar(
                "Aguarde o build ou release atual terminar.",
                cor="#d9a441",
                duracao=4000,
            )
            return
        try:
            from _MOTORES_.EXECUTAVEL.venv_projeto import achar_python_projeto
            requisitos_atuais = (
                self._lista_reqs.valores() if self._lista_reqs else []
            )
            python_venv = self._python_venv_build or achar_python_projeto(raiz)
            if not python_venv:
                self._notificar(
                    "✘ A auto-detecção precisa da .venv do projeto.",
                    cor="#e05252",
                    duracao=6000,
                )
                return

            from _MOTORES_.EXECUTAVEL.exec_local.auto_deteccao import (
                AutoDeteccaoThread,
            )

            self._btn_auto.setEnabled(False)
            if self._btn_build:
                self._btn_build.setEnabled(False)
            self._lbl_status.setText("Preparando auto-detecção…")
            self._lbl_status.setStyleSheet("font-size:10px; color:#4a9fd9;")
            self._thread_auto_deteccao = AutoDeteccaoThread(
                raiz,
                requisitos_atuais,
                python_venv,
                self,
                modo=self._modo,
            )
            self._thread_auto_deteccao.progresso.connect(
                self._ao_progresso_auto_deteccao
            )
            self._thread_auto_deteccao.concluido.connect(
                self._ao_auto_deteccao_concluida
            )
            self._thread_auto_deteccao.finished.connect(
                self._ao_thread_auto_deteccao_finalizada
            )
            self._thread_auto_deteccao.start()
            log.info(_ARQ, "_auto_detectar", f"análise em segundo plano iniciada: {raiz}")
        except Exception as exc:
            if self._btn_auto:
                self._btn_auto.setEnabled(True)
            if self._btn_build:
                self._btn_build.setEnabled(True)
            log.erro(_ARQ, "_auto_detectar", str(exc))
            self._notificar(
                f"✘ Não foi possível iniciar a auto-detecção: {exc}",
                cor="#e05252",
                duracao=6000,
            )

    def _ao_progresso_auto_deteccao(self, mensagem: str) -> None:
        if self._lbl_status:
            self._lbl_status.setText(f"🔍 {mensagem}")
            self._lbl_status.setStyleSheet("font-size:10px; color:#4a9fd9;")

    def _ao_auto_deteccao_concluida(
        self,
        campos_auto: dict,
        erro: str,
    ) -> None:
        if erro:
            self._notificar(
                f"✘ Erro na auto-detecção: {erro}",
                cor="#e05252",
                duracao=7000,
            )
            return
        try:
            self._carregar()
        except Exception as exc:
            log.erro(_ARQ, "_ao_auto_deteccao_concluida", str(exc))
            self._notificar(
                f"✘ A análise terminou, mas a tela não atualizou: {exc}",
                cor="#e05252",
                duracao=7000,
            )
            return
        n_deps = len(campos_auto.get("dependencias", []))
        n_assets = len(campos_auto.get("add_data", []))
        n_hidden = len(campos_auto.get("hidden_imports", []))
        self._notificar(
            f"✔ Auto-detectado: {n_deps} dep(s), {n_assets} asset(s), "
            f"{n_hidden} hidden_import(s). Confira e salve.",
            cor="#4a9fd9",
            duracao=7000,
        )
        log.ok(
            _ARQ,
            "_ao_auto_deteccao_concluida",
            f"detecção concluída: {n_deps} deps, {n_assets} assets, {n_hidden} imports",
        )

    def _ao_thread_auto_deteccao_finalizada(self) -> None:
        self._finalizar_thread("_thread_auto_deteccao")
        if self._btn_auto:
            self._btn_auto.setEnabled(True)
        if self._btn_build:
            self._btn_build.setEnabled(True)

    # ──────────────────────────────────────────────────────────────────
    # Carregamento / Salvamento
    # ──────────────────────────────────────────────────────────────────

    def _carregar(self) -> None:
        dados = _carregar_json(self._caminho)
        self._ultimo_mtime = (
            os.path.getmtime(self._caminho) if os.path.isfile(self._caminho) else 0.0
        )
        self._construir_campos(dados)
        self._atualizar_botao_principal()
        self._atualizar_botoes_link_github()
        self._aplicar_tema()
        self._popular_paineis_esquerda()
        self._notificar("Carregado.", cor="#555", duracao=2000)

    def _atualizar_botao_principal(self) -> None:
        """Atualiza ações e título para a configuração independente do modo."""
        if self._lbl_titulo is not None:
            self._lbl_titulo.setText(
                "🚀  .hen/release/release.json" if self._modo == "release"
                else "⚙  .hen/executavel/executavel.json"
            )
        em_release = self._modo == "release"
        if self._btn_auto is not None:
            self._btn_auto.setVisible(True)
        if self._btn_limpar_release is not None:
            self._btn_limpar_release.setVisible(em_release)
        if self._btn_build is None:
            return
        if em_release:
            self._btn_build.setText("Enviar release")
            self._btn_build.setToolTip(
                "Usa a configuração separada de .hen/release/release.json, "
                "envia os arquivos de configuração e cria a tag para o GitHub Actions."
            )
        else:
            self._btn_build.setText("▶  Criar executável")
            self._btn_build.setToolTip(
                "Procura PyInstaller na .venv do projeto e na _venv_hen_ compartilhada.\n"
                "Só instala na .venv do projeto se não encontrar em nenhuma."
            )

    def _sincronizar_projeto(self) -> None:
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup as HenPopup

        raiz = self._raiz_projeto()
        if not os.path.isdir(raiz):
            return
        if self._modo == "release":
            if not self._salvar():
                return
            try:
                local = ler_config_executavel_se_existir(raiz)
                atual = ler_config_release_se_existir(raiz)
                campos_build = {
                    "ponto_entrada": "Arquivo inicial",
                    "icone": "Ícone",
                    "console": "Opção de console",
                }
                conflitos = [
                    rotulo
                    for campo, rotulo in campos_build.items()
                    if atual.get(campo) not in (None, "")
                    and atual.get(campo) != local.get(campo)
                ]
                if conflitos and not HenPopup.confirmar(
                    "Sincronizar projeto",
                    "Substituir configurações de build diferentes no Release?",
                    informativo=(
                        "Serão atualizados: "
                        + ", ".join(conflitos)
                        + ". Nome, versão e repositório externo já preenchidos "
                        "serão preservados."
                    ),
                    parent=self,
                ):
                    return
                copiar_config_local_para_release(raiz)
                if self._painel_executavel is not None:
                    self._painel_executavel.set_projeto(raiz)
                self._atualizar_watcher_config()
                self._carregar()
            except Exception as exc:
                log.erro(_ARQ, "_sincronizar_projeto", str(exc))
                HenPopup.erro(
                    "Falha ao sincronizar projeto",
                    f"Não foi possível sincronizar a configuração local:\n{exc}",
                    parent=self,
                )
                return
        self._auto_detectar()

    def _limpar_configuracao_release(self) -> None:
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup as HenPopup

        raiz = Path(self._raiz_projeto()).resolve()
        pasta_release = raiz / ".hen" / "release"
        workflow = raiz / ".github" / "workflows" / "release-executavel.yml"
        if self._modo != "release":
            return
        if not HenPopup.confirmar(
            "Limpar Release",
            "Remover a configuração e os arquivos gerados do Release?",
            informativo=(
                "Será removida toda a pasta .hen/release/, inclusive arquivos "
                "adicionais que estejam nela, e "
                ".github/workflows/release-executavel.yml. A configuração do "
                "Executável Local, os demais arquivos do projeto e o histórico "
                "Git não serão removidos."
            ),
            sim="Limpar Release",
            nao="Cancelar",
            parent=self,
        ):
            return
        try:
            if pasta_release.is_dir():
                shutil.rmtree(pasta_release)
            if workflow.is_file():
                workflow.unlink()
            if self._painel_executavel is not None:
                self._painel_executavel.resetar_config_release()
            self._atualizar_watcher_config()
            self._carregar()
            self._notificar(
                "Configuração do Release removida.",
                cor="#d9a441",
                duracao=4000,
            )
        except OSError as exc:
            HenPopup.erro(
                "Falha ao limpar Release",
                f"Não foi possível remover todos os arquivos do Release:\n{exc}",
                parent=self,
            )

    def _ao_clicar_principal(self) -> None:
        if self._modo == "release":
            self._iniciar_release()
        else:
            self._iniciar_build()

    def _abrir_link_github(self, aba: str) -> None:
        """aba: 'actions' ou 'releases'. Abre no navegador padrão."""
        if aba == "releases":
            configuracao = _carregar_json(self._caminho)
            if configuracao.get("release_externo"):
                conta = self._host.github_account_login()
                if isinstance(conta, CapabilityUnavailable):
                    from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup
                    henPopup.aviso(
                        "Conta GitHub indisponível",
                        conta.message,
                        parent=self,
                    )
                    return
                repositorio = str(configuracao.get("repo_externo") or "").strip()
                if not repositorio:
                    return
                QDesktopServices.openUrl(
                    QUrl(f"https://github.com/{conta}/{repositorio}/releases")
                )
                return
        if not self._url_repo_github:
            self._url_repo_github = self._url_repositorio_github()
        if not self._url_repo_github:
            from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup
            henPopup.aviso(
                "Repositório não encontrado",
                "Não consegui identificar a URL do repositório remoto (origin).\n"
                "Conecte o projeto pela aba Git primeiro.",
                parent=self,
            )
            return
        QDesktopServices.openUrl(QUrl(f"{self._url_repo_github}/{aba}"))

    def _atualizar_botoes_link_github(self) -> None:
        """Mostra os atalhos 'Ver Actions' / 'Ver Releases' só no modo release
        (não fazem sentido pro build local, que não sobe nada pro GitHub)."""
        mostrar = (self._modo == "release")
        self._btn_ver_actions.setVisible(mostrar)
        self._btn_ver_releases.setVisible(mostrar)

    def _popular_paineis_esquerda(
        self, *, recalcular_arvore: bool = False
    ) -> None:
        """Popula requirements.txt e árvore na coluna esquerda.

        Lê os arquivos da pasta do modo selecionado.
        Se arvore.txt ainda não existir, monta a prévia da árvore em memória
        usando a raiz do projeto, sem executar Sincronizar projeto ou iniciar
        o build.
        """
        pasta = self._pasta_exe()

        # ── requirements.txt (da pasta executável) ───────────────────────
        if self._txt_requirements is not None:
            req_path = os.path.join(pasta, "requirements.txt")
            if os.path.isfile(req_path):
                try:
                    with open(req_path, "r", encoding="utf-8") as f:
                        self._txt_requirements.setPlainText(f.read())
                except Exception:
                    self._txt_requirements.setPlainText(
                        "(erro ao ler requirements.txt)")
            else:
                self._txt_requirements.setPlainText(
                    "# requirements.txt ainda não gerado\n"
                    "# Clique em  Sincronizar projeto  para criar.")

        # ── árvore (lê o arquivo que acabou de ser gravado) ──────────────
        if self._txt_arvore is not None:
            arv_path = os.path.join(pasta, "arvore.txt")
            if os.path.isfile(arv_path) and not recalcular_arvore:
                try:
                    with open(arv_path, "r", encoding="utf-8") as f:
                        self._txt_arvore.setPlainText(f.read())
                except Exception:
                    self._txt_arvore.setPlainText("(erro ao ler arvore.txt)")
            else:
                raiz = Path(self._raiz_projeto())
                if not raiz.is_dir():
                    self._txt_arvore.setPlainText(
                        "(raiz do projeto não encontrada)"
                    )
                    return
                try:
                    itens = gerar_arvore(
                        str(raiz),
                        GitIgnore.from_project(raiz),
                    )
                    linhas = []
                    for item in itens:
                        linhas.append(f"{item['pasta']}/")
                        linhas.extend(
                            f"  {nome}" for nome in item["arquivos"]
                        )
                    self._txt_arvore.setPlainText(
                        "\n".join(linhas)
                        if linhas
                        else "(nenhum arquivo visível no projeto)"
                    )
                except Exception as exc:
                    log.erro(
                        _ARQ,
                        "_popular_paineis_esquerda",
                        f"falha ao montar árvore do projeto: {exc!r}",
                    )
                    self._txt_arvore.setPlainText(
                        f"(erro ao carregar árvore do projeto: {exc})"
                    )

    def _salvar(self) -> bool:
        if self._lista_extras and not self._lista_extras.confirmar_itens_manuais():
            return False
        dados = self._ler_controles()
        if dados is None:
            return False
        self._salvando = True
        try:
            if self._modo == "release":
                salvar_config_release(self._raiz_projeto(), dados)
                ok = True
            else:
                salvar_config_executavel(self._raiz_projeto(), dados)
                ok = True
        except Exception as exc:
            log.erro(_ARQ, "_salvar", str(exc))
            ok = False
        finally:
            QTimer.singleShot(1200, lambda: setattr(self, "_salvando", False))
        if ok:
            self._ultimo_mtime = (
                os.path.getmtime(self._caminho) if os.path.isfile(self._caminho) else 0.0
            )
            if self._caminho not in self._watcher.files():
                self._watcher.addPath(self._caminho)
            self._notificar("✔  Salvo.", cor="#4ec994", duracao=3000)
            log.ok(_ARQ, "_salvar", f"executavel.json salvo: {self._caminho}")
            return True
        else:
            self._notificar("✘  Erro ao salvar.", cor="#e05252", duracao=5000)
            return False

    def _ler_controles(self) -> dict | None:
        """Lê o formulário avançado e os campos básicos do painel lateral."""
        try:
            # Mantém campos anteriores como fallback quando o painel lateral
            # não está disponível; com MainWindow, o painel fornece os valores atuais.
            dados_existentes = _carregar_json(self._caminho)
            configuracao_painel = None
            ler_configuracao = getattr(
                self._painel_executavel, "obter_configuracao", None
            )
            if callable(ler_configuracao):
                configuracao_painel = ler_configuracao(self._modo)
                if configuracao_painel is None:
                    return None
            dados = {
                "nome":               dados_existentes.get("nome", ""),
                "versao":             dados_existentes.get("versao", "0.1.0"),
                "release_externo":    dados_existentes.get("release_externo", False),
                "repo_externo":       dados_existentes.get("repo_externo", ""),
                "pasta_repo_externo": dados_existentes.get("pasta_repo_externo", ""),
                "icone":              dados_existentes.get("icone", ""),
                "ponto_entrada":      dados_existentes.get("ponto_entrada", "main.py"),
                "modo":               self._modo,
                "onefile":            (self._chk_onefile.isChecked()           if self._chk_onefile       else False),
                "console":            (self._chk_console.isChecked()           if self._chk_console      else False),
                "hidden_imports":     (self._lista_hidden.valores()            if self._lista_hidden      else []),
                "collect_submodules": (self._lista_collect_sub.valores()       if self._lista_collect_sub else []),
                "arquivos_extra":     (self._lista_extras.valores()            if self._lista_extras      else []),
            }
            if self._modo == "release":
                dados["requirements"] = (
                    self._lista_reqs.valores() if self._lista_reqs else []
                )
            else:
                dados["requirements_extra"] = (
                    self._lista_reqs.valores() if self._lista_reqs else []
                )
            if configuracao_painel is not None:
                dados.update(configuracao_painel)
            # preserva campos auto-gerados somente leitura (dependencias, add_data, collect_all)
            dados.update(self._config_auto)
            return dados
        except Exception as e:
            log.erro(_ARQ, "_ler_controles", str(e))
            return None

    # ──────────────────────────────────────────────────────────────────
    # Build pipeline
    # ──────────────────────────────────────────────────────────────────

    def _escrever_build(self, texto: str) -> None:
        """Escreve linha no terminal de build embutido."""
        if self._terminal_output is None:
            return
        try:
            texto = traduzir(str(texto), contexto="EXECUTAVEL")
            cursor = self._terminal_output.textCursor()
            from PySide6.QtGui import QTextCursor
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(texto + "\n")
            self._terminal_output.setTextCursor(cursor)
            self._terminal_output.verticalScrollBar().setValue(
                self._terminal_output.verticalScrollBar().maximum()
            )
        except RuntimeError:
            pass

    def _mostrar_terminal_build(self) -> None:
        if self._frame_terminal:
            if self._terminal_output:
                self._terminal_output.clear()
            self._frame_terminal.setVisible(True)
        pai = self.parentWidget()
        while pai is not None:
            if isinstance(pai, QTabWidget):
                try:
                    indice = pai.indexOf(self)
                    if indice >= 0:
                        pai.setCurrentIndex(indice)
                        pai.setVisible(True)
                        return
                except RuntimeError:
                    return
            pai = pai.parentWidget()

    def _set_status_build(self, msg: str, cor: str = "#888") -> None:
        if self._lbl_build_status:
            self._lbl_build_status.setText(msg)
            self._lbl_build_status.setStyleSheet(
                f"font-size:10px; color:{cor}; font-family:Consolas; background:transparent;"
            )

    def _travar_btn_build(self, travado: bool) -> None:
        for botao, habilitado in (
            (self._btn_build, not travado),
            (self._btn_stop, travado),
        ):
            try:
                if botao is not None:
                    botao.setEnabled(habilitado)
            except RuntimeError:
                continue

    def _restaurar_cursor_release(self) -> None:
        cursor = self._cursor_release_original
        self._cursor_release_original = None
        if not self._cursor_release_definido:
            return
        self._cursor_release_definido = False
        try:
            if cursor is not None:
                self.setCursor(cursor)
            else:
                self.unsetCursor()
        except Exception:
            pass

    def _parar_build(self) -> None:
        """Cancela o processo ativo ou impede o .spec de iniciar PyInstaller."""
        thread_spec = self._thread_spec
        if thread_spec is not None:
            self._spec_cancelado = True
            if thread_spec.isRunning():
                parar = getattr(thread_spec, "parar", None)
                if callable(parar):
                    parar()
                else:
                    thread_spec.requestInterruption()
            mensagem = (
                "Cancelamento solicitado; aguardando a geração do .spec "
                "terminar. O PyInstaller não será iniciado."
            )
            self._escrever_build(f"\n■  {mensagem}")
            self._set_status_build(mensagem, "#e08a8a")
            log.aviso(
                _ARQ,
                "_parar_build",
                "cancelamento solicitado durante geração do .spec",
            )
            return

        cancelado = False
        for atributo in ("_thread_pip", "_thread_pi", "_thread_release"):
            thread = getattr(self, atributo, None)
            if thread is not None:
                thread.parar()
                cancelado = True
        if cancelado:
            self._escrever_build("\n■  Build cancelado pelo usuário")
            self._set_status_build("■  Build cancelado pelo usuário", "#e08a8a")
            log.aviso(_ARQ, "_parar_build", "build cancelado pelo usuário")
            if self._thread_release is not None:
                # O worker ainda precisa emitir concluido para liberar a UI.
                if self._btn_stop:
                    self._btn_stop.setEnabled(False)
                return
        self._travar_btn_build(False)

    def _finalizar_thread(self, atributo: str) -> None:
        thread = getattr(self, atributo, None)
        if thread is not None:
            try:
                thread.disconnect()
            except (RuntimeError, TypeError):
                pass
            thread.deleteLater()
            setattr(self, atributo, None)

    def _reportar_erro_build(self, mensagem: str, exc=None) -> None:
        detalhe = str(mensagem)
        if exc is not None and str(exc) not in detalhe:
            detalhe = f"{detalhe}: {exc}"
        self._travar_btn_build(False)
        self._set_status_build(f"✘  {mensagem}", "#e05252")
        self._escrever_build(f"\n✘ {detalhe}")
        log.erro(_ARQ, "_iniciar_build", detalhe)

    def _iniciar_build(self) -> None:
        """Mostra o terminal e reporta falhas síncronas do pipeline."""
        log.info(_ARQ, "_iniciar_build", f"início do build local: {self._caminho}")
        try:
            self._mostrar_terminal_build()
            self._iniciar_build_pipeline()
        except Exception as exc:
            self._reportar_erro_build(
                "Falha ao iniciar o build local", exc
            )

    def _iniciar_build_pipeline(self) -> None:
        """Botão ▶ Criar executável: salva → valida → inicia pipeline."""
        from _MOTORES_.EXECUTAVEL.venv_projeto import (
            achar_python_projeto,
            comando_instalacao_pyinstaller,
            resolver_python_pyinstaller,
        )
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup as HenPopup

        raiz = self._raiz_projeto()
        log.info(
            _ARQ,
            "_iniciar_build",
            f"verificando configuração e ambiente Python em {raiz}",
        )

        # Salva primeiro: o nome e a versão usados pelo build vêm da configuração
        # já sincronizada com os campos básicos e com VERSION.
        if not self._salvar():
            return

        # Valida nome (lido do JSON — gerenciado pelo PainelExecutavel)
        nome = _carregar_json(self._caminho).get("nome", "").strip()
        if not nome:
            mensagem = (
                "Preencha o campo 'Nome' no painel esquerdo antes de criar "
                "o executável."
            )
            self._reportar_erro_build(mensagem)
            HenPopup.aviso("Campo obrigatório", mensagem, parent=self)
            return

        # Verifica .venv
        python_venv = achar_python_projeto(raiz)
        if not python_venv:
            mensagem = (
                "Nenhuma .venv encontrada no projeto. Crie uma .venv e tente "
                "novamente."
            )
            self._reportar_erro_build(mensagem)
            HenPopup.aviso("Sem ambiente virtual", mensagem, parent=self)
            return

        self._python_venv_build = python_venv
        from _MOTORES_.EXECUTAVEL.config import ler_config_executavel
        self._config_build = ler_config_executavel(raiz)

        self._travar_btn_build(True)
        self._mostrar_terminal_build()
        nome_versao = f"{self._config_build.get('nome')} {self._config_build.get('versao')}"
        self._set_status_build(f"▶  Build: {nome_versao}", "#c792ea")
        self._escrever_build(f"=== Build: {nome_versao} ===")

        # A _venv_hen_ compartilhada é a segunda opção; não usar a venv de
        # desenvolvimento da IDE como substituta do ambiente global do usuário.
        python_compartilhado = self._host.shared_python_executable()
        if isinstance(python_compartilhado, CapabilityUnavailable):
            python_compartilhado = None
        log.info(
            _ARQ,
            "_iniciar_build",
            "verificando PyInstaller na .venv do projeto e na venv compartilhada",
        )
        python_pyinstaller, instalar_pyinstaller = resolver_python_pyinstaller(
            python_venv, python_compartilhado
        )
        log.info(
            _ARQ,
            "_iniciar_build",
            f"verificação do PyInstaller concluída: python={python_pyinstaller!r}; "
            f"instalar={instalar_pyinstaller}",
        )
        if not python_pyinstaller:
            self._reportar_erro_build(
                "Não foi possível selecionar o Python da .venv para instalar "
                "o PyInstaller."
            )
            return

        if not instalar_pyinstaller:
            self._python_pyinstaller_build = python_pyinstaller
            origem = (
                "venv do projeto"
                if python_pyinstaller == python_venv
                else "_venv_hen_ compartilhada"
            )
            self._escrever_build(f"PyInstaller encontrado na {origem}.")
            self._escrever_build(f"Python do build: {python_pyinstaller}\n")
            log.info(
                _ARQ,
                "_iniciar_build",
                f"PyInstaller encontrado na {origem}: {python_pyinstaller}",
            )
            self._iniciar_geracao_spec()
            return

        # Só instala se não encontrou PyInstaller na venv do projeto nem na
        # _venv_hen_ compartilhada. A instalação fica na venv do projeto.
        self._python_pyinstaller_build = python_venv
        self._escrever_build(
            "PyInstaller ausente nas duas venvs; instalando na .venv do projeto.\n"
            f"Python do build: {python_venv}\n"
        )
        log.info(
            _ARQ,
            "_iniciar_build",
            f"PyInstaller ausente nas duas venvs; instalação na venv do projeto: {python_venv}",
        )
        self._set_status_build("Instalando PyInstaller...", "#c792ea")
        from _MOTORES_.EXECUTAVEL.processo import ProcessoThread
        self._thread_pip = ProcessoThread(
            comando_instalacao_pyinstaller(python_venv),
            raiz,
            self,
            host=self._host,
        )
        self._thread_pip.linha.connect(self._escrever_build)
        self._thread_pip.concluido.connect(self._ao_pip_concluido)
        self._thread_pip.start()
        log.info(_ARQ, "_iniciar_build", "pip install iniciado")

    def _ao_pip_concluido(self, codigo: int) -> None:
        self._finalizar_thread("_thread_pip")
        if codigo != 0:
            self._travar_btn_build(False)
            self._set_status_build(f"✘  pip falhou (código {codigo})", "#e05252")
            self._escrever_build(f"\n✘ Falha ao instalar PyInstaller (código {codigo}).")
            log.erro(_ARQ, "_ao_pip_concluido", f"código {codigo}")
            return

        self._iniciar_geracao_spec()

    def _iniciar_geracao_spec(self) -> None:
        """Gera o .spec após encontrar ou instalar o PyInstaller."""
        self._escrever_build("\nPyInstaller pronto. Gerando .spec...\n")
        self._set_status_build("Gerando .spec...", "#c792ea")

        raiz = self._raiz_projeto()
        caminhos_analise = []
        if self._python_pyinstaller_build != self._python_venv_build:
            # Mantém o interpretador do PyInstaller isolado. O .spec recebe o
            # site-packages do projeto apenas como caminho para analisar o app.
            from _MOTORES_.EXECUTAVEL.requirements import site_packages_projeto

            site_packages = site_packages_projeto(raiz)
            if not site_packages:
                self._travar_btn_build(False)
                self._set_status_build("✘  Dependências do projeto indisponíveis", "#e05252")
                self._escrever_build(
                    "\n✘ Não foi possível localizar site-packages na .venv do projeto "
                    "para a análise do executável."
                )
                log.erro(
                    _ARQ,
                    "_iniciar_geracao_spec",
                    f"site-packages do projeto não encontrado: {raiz}",
                )
                return
            caminhos_analise.append(str(site_packages))

        from _MOTORES_.EXECUTAVEL.exec_local.gerador_spec import GerarSpecThread
        self._spec_cancelado = False
        self._thread_spec = GerarSpecThread(
            self._python_pyinstaller_build,
            raiz,
            self._config_build,
            self._config_build.get("hidden_imports", []),
            self,
            analysis_paths=caminhos_analise,
        )
        self._thread_spec.progresso.connect(self._escrever_build)
        self._thread_spec.concluido.connect(self._ao_spec_gerado)
        self._thread_spec.start()
        log.info(_ARQ, "_iniciar_geracao_spec", "GerarSpecThread iniciada")

    def _ao_spec_gerado(self, caminho_spec: str, erro: str) -> None:
        cancelado = self._spec_cancelado
        self._spec_cancelado = False
        self._finalizar_thread("_thread_spec")
        if cancelado:
            self._travar_btn_build(False)
            self._set_status_build("■  Build cancelado", "#e08a8a")
            self._escrever_build(
                "\n■ Build cancelado antes do PyInstaller; a geração do .spec terminou."
            )
            self._config_build = None
            log.info(
                _ARQ,
                "_ao_spec_gerado",
                "build cancelado antes de iniciar PyInstaller",
            )
            return
        if erro:
            self._travar_btn_build(False)
            self._set_status_build("✘  Falha ao gerar .spec", "#e05252")
            self._escrever_build(f"\n✘ Falha ao gerar .spec:\n{erro}")
            log.erro(_ARQ, "_ao_spec_gerado", erro)
            return

        self._escrever_build(f".spec gerado: {os.path.basename(caminho_spec)}")
        self._escrever_build("Rodando PyInstaller...\n")
        self._set_status_build("Rodando PyInstaller...", "#c792ea")

        raiz = self._raiz_projeto()
        dist = os.path.join(raiz, "dist")
        work = os.path.join(raiz, ".hen", "executavel", "build", "work")

        from _MOTORES_.EXECUTAVEL.venv_projeto import comando_execucao_pyinstaller
        from _MOTORES_.EXECUTAVEL.processo import ProcessoThread
        self._thread_pi = ProcessoThread(
            comando_execucao_pyinstaller(
                self._python_pyinstaller_build,
                caminho_spec,
                dist,
                work,
            ),
            raiz,
            self,
            host=self._host,
        )
        self._thread_pi.linha.connect(self._escrever_build)
        self._thread_pi.concluido.connect(self._ao_pyinstaller_concluido)
        self._thread_pi.start()
        log.info(_ARQ, "_ao_spec_gerado", "PyInstaller iniciado")

    def _ao_pyinstaller_concluido(self, codigo: int) -> None:
        self._finalizar_thread("_thread_pi")
        self._travar_btn_build(False)
        nome    = self._config_build.get("nome", "app") if self._config_build else "app"
        onefile = self._config_build.get("onefile") if self._config_build else False
        destino = os.path.join("dist", f"{nome}.exe" if onefile else nome)
        if codigo == 0:
            self._set_status_build(f"✔  {destino}", "#4ec994")
            self._escrever_build(f"\n✔ Executável gerado em {destino}")
            log.ok(_ARQ, "_ao_pyinstaller_concluido", f"build ok: {destino}")
            # build concluído — nenhuma ação extra no painel esquerdo
        else:
            self._set_status_build(f"✘  Build falhou (código {codigo})", "#e05252")
            self._escrever_build(f"\n✘ Build falhou (código {codigo}).")
            log.erro(_ARQ, "_ao_pyinstaller_concluido", f"código {codigo}")
        self._config_build = None

    # ──────────────────────────────────────────────────────────────────
    # Release pipeline (GitHub) — mesmo JSON/formulário do build local,
    # só troca o que o botão principal faz quando modo == "release".
    # ──────────────────────────────────────────────────────────────────

    def _iniciar_release(self) -> None:
        """Gera workflow/build e publica sem gravar credenciais no remoto."""
        from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup as HenPopup
        from _MOTORES_.EXECUTAVEL.venv_projeto import achar_python_projeto

        if self._operacao_em_andamento:
            return
        raiz = self._raiz_projeto()
        if not self._salvar():
            HenPopup.aviso(
                "Configuração não salva",
                "Corrija os campos inválidos antes de iniciar o release.",
                parent=self,
            )
            return
        dados_iniciais = _carregar_json(self._caminho)
        config_para_release = dict(dados_iniciais)
        nome = str(config_para_release.get("nome") or dados_iniciais.get("nome", "")).strip()
        if not nome:
            HenPopup.aviso(
                "Campo obrigatório", "Preencha o nome na aba Executável.", parent=self
            )
            return
        from COMPARTILHADO_.versionamento import (
            gravar_versao,
            normalizar_versao,
            obter_versao_atual,
        )

        versao = obter_versao_atual(raiz, consultar_git=False)
        if not versao:
            versao = normalizar_versao(
                config_para_release.get("versao")
                or dados_iniciais.get("versao")
                or "v0.1.0"
            )
        if not versao:
            HenPopup.aviso("Versão inválida", "Use uma versão como 1.2.3.", parent=self)
            return
        try:
            versao = gravar_versao(raiz, versao)
            config_para_release["versao"] = versao[1:]
            salvar_config_release(raiz, config_para_release)
            campo_versao = getattr(self._painel_executavel, "_versao", None)
            if campo_versao is not None:
                campo_versao.setText(versao[1:])
        except (OSError, ValueError, TypeError) as exc:
            HenPopup.aviso(
                "Não foi possível sincronizar VERSION",
                str(exc),
                parent=self,
            )
            return
        python_venv = achar_python_projeto(raiz)
        if not python_venv:
            HenPopup.aviso(
                "Sem ambiente virtual",
                "Crie a .venv do projeto antes de publicar o executável.",
                parent=self,
            )
            return
        git_instalado = self._host.git_installed()
        if isinstance(git_instalado, CapabilityUnavailable):
            HenPopup.aviso("Git indisponível", git_instalado.message, parent=self)
            return
        if not git_instalado:
            HenPopup.aviso("Git não encontrado", "Instale o Git e tente novamente.", parent=self)
            return
        tem_repositorio = self._host.git_has_repository(raiz)
        if isinstance(tem_repositorio, CapabilityUnavailable):
            HenPopup.aviso(
                "Git indisponível", tem_repositorio.message, parent=self
            )
            return
        if not tem_repositorio:
            HenPopup.aviso(
                "Sem repositório Git",
                "Conecte o projeto pela aba Git antes de publicar o release.",
                parent=self,
            )
            return
        sessao = self._host.github_session_available()
        if isinstance(sessao, CapabilityUnavailable):
            HenPopup.aviso("GitHub indisponível", sessao.message, parent=self)
            return
        if not sessao:
            self._mostrar_guia_token_escopos(["repo", "workflow"])
            return

        release_externo = None
        if config_para_release.get("release_externo"):
            from _MOTORES_.EXECUTAVEL.config import (
                nome_repo_externo_valido,
                obter_pasta_repo_externo,
            )

            nome_repo = str(config_para_release.get("repo_externo") or "").strip()
            if not nome_repo_externo_valido(nome_repo):
                HenPopup.aviso(
                    "Repositório público inválido",
                    "Informe um nome válido para o repositório público separado.",
                    parent=self,
                )
                return
            conta = self._host.github_account_login()
            if isinstance(conta, CapabilityUnavailable):
                HenPopup.aviso("Conta GitHub indisponível", conta.message, parent=self)
                return
            origem_privada = self._host.github_repository_url(raiz)
            if isinstance(origem_privada, CapabilityUnavailable):
                HenPopup.aviso("Remoto inválido", origem_privada.message, parent=self)
                return
            partes_privadas = [
                parte
                for parte in urlsplit(origem_privada).path
                .removesuffix(".git")
                .split("/")
                if parte
            ]
            if (
                len(partes_privadas) == 2
                and "/".join(parte.casefold() for parte in partes_privadas)
                == f"{conta}/{nome_repo}".casefold()
            ):
                HenPopup.aviso(
                    "Destino externo igual ao código",
                    "O repositório público de distribuição precisa ser diferente "
                    "do origin privado do projeto.",
                    parent=self,
                )
                return
            pasta_repo = obter_pasta_repo_externo(raiz, nome_repo)
            if not pasta_repo:
                HenPopup.aviso(
                    "Pasta de distribuição inválida",
                    "Não foi possível calcular a pasta irmã do repositório.",
                    parent=self,
                )
                return
            config_para_release.update(
                {
                    "repo_externo": nome_repo,
                    "pasta_repo_externo": pasta_repo,
                }
            )
            release_externo = {
                "habilitado": True,
                "owner": conta,
                "nome": nome_repo,
                "pasta": pasta_repo,
            }
            confirmar = HenPopup.confirmar(
                "Confirmar release externo",
                (
                    f"O executável será publicado em <b>{conta}/{nome_repo}</b>, "
                    "um repositório público separado. O código continuará no "
                    "origin privado; somente o README será preparado na pasta "
                    "irmã e o workflow publicará o executável."
                ),
                informativo=(
                    "A IDE criará ou usará o repositório público e salvará o token "
                    "da sessão GitHub atual como secret RELEASE_EXTERN_TOKEN no "
                    "repositório privado. O token será cifrado antes do envio, mas "
                    "mantém os escopos da sessão (incluindo repo, workflow e "
                    "delete_repo, que permite apagar repositórios). Workflows "
                    "autorizados no repositório privado poderão usá-lo."
                ),
                parent=self,
            )
            if not confirmar:
                return

        regras_git = GitIgnore.from_project(raiz)
        extras_ignorados = []
        for item in config_para_release.get("arquivos_extra", []) or []:
            if not isinstance(item, dict) or not item.get("origem"):
                continue
            try:
                origem = Path(str(item["origem"]))
                if not origem.is_absolute():
                    origem = Path(raiz) / origem
                origem = origem.resolve()
                relativo = origem.relative_to(Path(raiz).resolve()).as_posix()
            except (OSError, ValueError):
                continue
            if item.get("incluir_ignorados") or (
                origem.exists()
                and regras_git.is_ignored(
                    relativo,
                    is_dir=origem.is_dir(),
                )
            ):
                extras_ignorados.append(relativo)
        if extras_ignorados:
            lista = "\n".join(f"• {item}" for item in extras_ignorados[:8])
            mais = (
                f"\n… e mais {len(extras_ignorados) - 8} item(ns)"
                if len(extras_ignorados) > 8
                else ""
            )
            HenPopup.aviso(
                "Item ignorado não pode ir no build remoto",
                "A exceção do .gitignore vale apenas para o executável local. "
                "O GitHub Actions não recebe esses arquivos por essa opção e "
                "a IDE não vai forçá-los para o repositório.\n\n"
                f"{lista}{mais}\n\n"
                "Remova esses caminhos dos arquivos extras para publicar o "
                "release, ou use Criar executável para incluí-los localmente.",
                parent=self,
            )
            return

        req_rel = ".hen/release/requirements.txt"
        if not os.path.isfile(os.path.join(raiz, req_rel)):
            HenPopup.aviso(
                "Requirements do Release ausentes",
                "Salve a configuração do Release para gerar "
                ".hen/release/requirements.txt.",
                parent=self,
            )
            return
        tag = versao

        try:
            from _MOTORES_.EXECUTAVEL.release.gerador_workflow import gerar_workflow_release
            repositorio_release = (
                f"{release_externo['owner']}/{release_externo['nome']}"
                if release_externo
                else None
            )
            caminho_yml = gerar_workflow_release(
                raiz,
                repositorio_externo=repositorio_release,
            )
        except Exception as exc:
            HenPopup.aviso(
                "Erro ao preparar release",
                f"Não foi possível gerar os arquivos do build:\n{exc}",
                parent=self,
            )
            log.erro(_ARQ, "_iniciar_release", str(exc))
            return

        yml_rel = os.path.relpath(caminho_yml, raiz).replace(os.sep, "/")
        json_rel = os.path.relpath(self._caminho, raiz).replace(os.sep, "/")
        req_rel = ".hen/release/requirements.txt"
        build_ci_rel = ".hen/release/build_ci.py"
        arquivos_release = [
            yml_rel,
            req_rel,
            json_rel,
            build_ci_rel,
            "VERSION",
        ]
        if release_externo:
            arquivos_release.append(".hen/release/atualizar_readme.py")
        branch = self._host.git_branch(raiz)
        if isinstance(branch, CapabilityUnavailable):
            HenPopup.aviso("Git indisponível", branch.message, parent=self)
            return
        branch = branch or "main"
        self._url_repo_github = self._url_repositorio_github()
        if not self._url_repo_github:
            HenPopup.aviso(
                "Remoto inválido",
                "Configure um remoto origin válido do GitHub antes de publicar.",
                parent=self,
            )
            return
        self._atualizar_botoes_link_github()
        self._operacao_em_andamento = True
        try:
            self._cursor_release_original = self.cursor()
            self.setCursor(Qt.WaitCursor)
            self._cursor_release_definido = True
            self._travar_btn_build(True)
            self._mostrar_terminal_build()
            self._set_status_build(f"🚀  Release: {nome} {tag}", "#4ec994")
            self._escrever_build(f"=== Release: {nome} {tag} ===")
            self._escrever_build(f"Branch: {branch}")
            self._escrever_build(f"Workflow gerado: {yml_rel}")
            self._escrever_build(
                "A autenticação será fornecida pela sessão da aba Git, sem expor o token."
            )

            from _MOTORES_.EXECUTAVEL.release.processo_release import (
                ProcessoReleaseThread,
            )
            self._thread_release = ProcessoReleaseThread(
                raiz,
                tag,
                arquivos_release,
                self._host,
                self,
                release_externo=release_externo,
            )
            self._thread_release.linha.connect(self._escrever_build)
            self._thread_release.permissoes_ausentes.connect(
                self._mostrar_guia_token_escopos
            )
            self._thread_release.concluido.connect(self._ao_release_concluido)
            self._thread_release.start()
        except Exception as exc:
            self._ao_release_concluido(
                False,
                f"Não foi possível iniciar a publicação do release: {exc}",
            )
            return
        log.info(_ARQ, "_iniciar_release", f"release iniciado: {nome} {tag}")

    def _mostrar_guia_token_escopos(self, escopos_ausentes) -> None:
        from COMPARTILHADO_.UTILITARIOS.guia_token_github import (
            mostrar_guia_token_github,
        )

        abrir_conta = getattr(self._host, "open_github_account", None)
        mostrar_guia_token_github(
            parent=self,
            escopos_ausentes=escopos_ausentes,
            abrir_conta=abrir_conta if callable(abrir_conta) else None,
        )

    def _ao_release_concluido(self, sucesso: bool, mensagem: str) -> None:
        try:
            try:
                self._finalizar_thread("_thread_release")
            except Exception as exc:
                log.aviso(
                    _ARQ,
                    "_ao_release_concluido",
                    f"Não foi possível finalizar a thread: {exc}",
                )
            if not sucesso:
                self._set_status_build("✘  Release falhou", "#e05252")
                self._escrever_build(f"\n✘ {mensagem}")
                log.erro(_ARQ, "_ao_release_concluido", mensagem)
                return
            self._set_status_build("✔  Release enviado", "#4ec994")
            self._escrever_build(
                f"\n✔ {mensagem} Acompanhe o build na aba Actions do GitHub."
            )
            log.ok(_ARQ, "_ao_release_concluido", mensagem)
            try:
                from COMPARTILHADO_.versionamento import registrar_release
                dados = _carregar_json(self._caminho)
                registrar_release(
                    self._raiz_projeto(),
                    dados.get("versao", ""),
                    f"Release {dados.get('nome', '')} publicado no GitHub.",
                )
            except Exception as exc:
                log.aviso(
                    _ARQ,
                    "_ao_release_concluido",
                    f"Não foi possível sincronizar VERSION: {exc}",
                )
        except Exception as exc:
            log.erro(
                _ARQ,
                "_ao_release_concluido",
                f"Falha ao concluir a operação: {exc}",
            )
        finally:
            self._operacao_em_andamento = False
            try:
                self._travar_btn_build(False)
            finally:
                self._restaurar_cursor_release()

    # ──────────────────────────────────────────────────────────────────
    # Tema / status
    # ──────────────────────────────────────────────────────────────────

    def _aplicar_tema(self) -> None:
        tema = self._host.get_theme()
        if isinstance(tema, CapabilityUnavailable):
            self._notificar(tema.message, cor="#e05252", duracao=5000)
            return
        fundo = tema.get("interface.fundo_painel", "#0f1f0f")
        texto = tema.get("interface.texto", "#c0c0c0")
        borda = tema.get("interface.borda", "#1a3a1a")
        entrada = tema.get("interface.inputs", fundo)
        fraco = tema.get("interface.texto_fraco", "#929aa5")
        hover = tema.get("interface.fundo_item_hover", "#263443")
        acento = tema.get(
            "interface.botao_run_fundo",
            tema.get("interface.botao_padrao_fundo", "#4ec994"),
        )
        acento_hover = tema.get("interface.botao_run_hover", "#6fae6f")
        self.setStyleSheet(
            f"QWidget {{ background: {fundo}; color: {texto}; }}"
            f"QLineEdit, QComboBox, QSpinBox {{ background: {entrada};"
            f" color: {texto}; border: 1px solid {borda};"
            f" border-radius: 3px; padding: 0 4px; }}"
            f"QLineEdit:focus, QComboBox:focus, QSpinBox:focus"
            f" {{ border-color: {acento}; }}"
            f"QLabel {{ color: {texto}; }}"
            f"QCheckBox {{ color: {texto}; background: transparent; spacing: 6px; }}"
            f"QCheckBox:disabled {{ color: {fraco}; }}"
            f"QCheckBox::indicator {{ width: 14px; height: 14px;"
            f" border: 1px solid {acento}; border-radius: 3px;"
            f" background: {entrada}; }}"
            f"QCheckBox::indicator:hover {{ border: 2px solid {acento_hover};"
            f" background: {hover}; }}"
            f"QCheckBox::indicator:checked {{ background: {acento};"
            f" border: 1px solid {acento}; }}"
            f"QScrollArea {{ border: none; }}"
            f"QFrame[frameShape='4'] {{ background: {borda}; }}"
        )
        from CONFIGURA_.gerenciador_tema import tema_global
        from COMPARTILHADO_.UTILITARIOS.tema_widgets import (
            aplicar_tema_widget_tree,
        )
        self.setProperty("_hen_tema_estilo_base", None)
        aplicar_tema_widget_tree(self, tema_global())
        self._aplicar_tema_botoes(tema)

    def atualizar_tema(self, _tema: dict | None = None) -> None:
        self._aplicar_tema()

    def _aplicar_tema_botoes(self, tema: dict) -> None:
        texto = tema.get("interface.texto", "#c0c0c0")
        texto_fraco = tema.get("interface.texto_desativado", "#929aa5")
        borda = tema.get("interface.borda", "#1a3a1a")
        fundo = tema.get(
            "interface.botao_padrao_fundo",
            tema.get("interface.fundo_painel", "#0f1f0f"),
        )
        texto_botao = tema.get(
            "interface.botao_padrao_texto",
            tema.get("interface.texto", texto),
        )
        hover = tema.get("interface.fundo_item_hover", "#263443")
        principal = tema.get("interface.botao_run_fundo", fundo)
        texto_principal = tema.get("interface.botao_run_texto", texto_botao)
        hover_principal = tema.get("interface.botao_run_hover", hover)
        erro = tema.get("editor.erro", "#e05252")

        def aplicar(botao, cor_fundo, cor_texto, cor_hover, cor_borda, negrito=False):
            if botao is None:
                return
            peso = "bold" if negrito else "normal"
            botao.setStyleSheet(f"""
                QPushButton {{
                    background: {cor_fundo};
                    color: {cor_texto};
                    border: 1px solid {cor_borda};
                    padding: 2px 10px;
                    font-size: 10px;
                    font-weight: {peso};
                    border-radius: 3px;
                }}
                QPushButton:hover {{ background: {cor_hover}; }}
                QPushButton:disabled {{
                    background: {tema.get("interface.fundo_painel", fundo)};
                    color: {texto_fraco};
                }}
            """)

        aplicar(self._btn_auto, fundo, texto_botao, hover, borda)
        aplicar(self._btn_salvar, fundo, texto_botao, hover, borda)
        aplicar(self._btn_limpar_release, fundo, texto_botao, hover, borda)
        aplicar(
            self._btn_build, principal, texto_principal,
            hover_principal, borda, negrito=True,
        )
        aplicar(
            self._btn_stop, tema.get("interface.fundo_painel", fundo),
            erro, hover, erro, negrito=True,
        )

    def _notificar(self, msg: str, cor: str = "#888", duracao: int = 2000) -> None:
        if self._lbl_status:
            self._lbl_status.setText(msg)
            self._lbl_status.setStyleSheet(f"font-size:10px; color:{cor};")
            QTimer.singleShot(duracao, lambda: (
                self._lbl_status.setText("") if self._lbl_status else None
            ))
        resultado = self._host.show_status(
            msg,
            duracao,
            error=cor.casefold() in {"#e05252", "#ff5555"},
        )
        if isinstance(resultado, CapabilityUnavailable):
            log.aviso(_ARQ, "_notificar", resultado.message)
