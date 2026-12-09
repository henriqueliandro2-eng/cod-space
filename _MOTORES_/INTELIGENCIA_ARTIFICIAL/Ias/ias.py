# 📁 _PAINEL_DIREITO_/Ias/ias.py
from datetime import datetime
import faulthandler
import io
import json
from pathlib import Path
import re
import threading
import time
import wave
from PySide6.QtCore import Qt, Signal, Slot, QThread, QObject, QTimer, QSize, QEvent
from PySide6.QtGui import QDragEnterEvent, QTextCursor
from PySide6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QWidget, QTextEdit, QPushButton, QToolButton, QFileDialog,             QApplication, QSizePolicy, QLineEdit, QMenu
from PySide6.QtCore import QPoint
from LOG_.log import log
from COMPARTILHADO_.UTILITARIOS.icones import icone_tema


def _diag(metodo: str, mensagem: str) -> None:
    """Log de diagnóstico para localizar travamentos na UI Qt."""
    try:
        log.info(
            "ias.py",
            metodo,
            f"{mensagem} | thread={threading.current_thread().name}"
            f"#{threading.get_ident()}",
        )
    except Exception:
        pass


def _diag_watchdog_inicio() -> bool:
    """Agenda um dump único se a chamada atual bloquear por 5 segundos."""
    try:
        destino = log.arquivo_direto
        if destino is None:
            return False
        faulthandler.dump_traceback_later(
            5.0,
            repeat=False,
            file=destino,
        )
        return True
    except Exception as exc:
        _diag("_diag_watchdog_inicio", f"watchdog indisponível: {exc}")
        return False


def _diag_watchdog_fim(ativo: bool) -> None:
    if not ativo:
        return
    try:
        faulthandler.cancel_dump_traceback_later()
    except Exception as exc:
        _diag("_diag_watchdog_fim", f"cancelamento indisponível: {exc}")
# ── Detecção de backend de gravação (compatível com Python 3.14+) ─────────────
# Tenta em ordem: sounddevice → pyaudio → ffmpeg subprocess
_RECORD_METHOD = None   # "sounddevice" | "pyaudio" | "ffmpeg" | None
_sd            = None   # módulo sounddevice, se disponível
_np            = None   # módulo numpy, se disponível

import shutil as _shutil
if _shutil.which("ffmpeg"):
    _RECORD_METHOD = "ffmpeg"

_VOZ         = _RECORD_METHOD is not None
_SAMPLE_RATE = 16000
_MAX_SEG     = 30
_SIL_RMS     = 150
_SIL_SEG     = 1.5

_RE_CODE = re.compile(r"```(\w*)\n?(.*?)```", re.DOTALL)

# Captura qualquer bloco HEN-* — single-line ou multi-line (com <<<FIM>>>)
# Usado em _conteudo() para substituir por _PillProtocolo colapsável.
#
# Dois padrões via alternação (|):
#   1. Comandos com argumento na primeira linha (HEN-RUN: cmd, HEN-CRIAR: path…)
#      opcionalmente seguidos de um bloco <<<TAG>>>…<<<FIM>>>
#   2. HEN-EXEC — sem argumento na linha, bloco <<<SCRIPT>>>…<<<FIM>>> obrigatório
_RE_HEN_BLOCO = re.compile(
    r"(HEN-(?:CRIAR|EDITAR|PATCH|DELETAR|LER|LISTAR|RUN|GIT|PIP|DEL):[^\n]+"
    r"(?:\n<<<[A-Z]+>>>.*?<<<FIM>>>)?"
    r"|HEN-EXEC[ \t]*\r?\n<<<SCRIPT>>>.*?<<<FIM>>>)",
    re.DOTALL,
)

# ── Caminhos clicáveis no chat ────────────────────────────────────────────────
# Detecta caminhos de arquivo/pasta (Windows ou unix) no texto da IA.
# Exige pelo menos um separador (/ ou \) para evitar falsos positivos.
# Não bate dentro de atributos HTML (lookbehind em ="').
_RE_CAMINHO_HEN = re.compile(
    r'(?<![="\'>/])([A-Za-z_][A-Za-z0-9_. -]*(?:[/\\][A-Za-z0-9_. -]*)+[/\\]?)'
)


def _abrir_caminho_hen(url: str, widget) -> None:
    """Roteia links de arquivos por IntelligenceHost, sem buscar a MainWindow."""
    if not url.startswith("hen-abrir://"):
        return
    caminho_raw = url[len("hen-abrir://"):]
    try:
        from urllib.parse import unquote as _unquote
        caminho_raw = _unquote(caminho_raw)
    except Exception:
        pass
    host = None
    atual = widget
    while atual is not None and host is None:
        host = getattr(atual, "_intelligence_host", None)
        obter_pai = getattr(atual, "parentWidget", None)
        atual = obter_pai() if callable(obter_pai) else None
    if host is None:
        return
    raiz = getattr(host, "project_path", None)
    if not raiz:
        return
    import os as _os

    caminho_abs = (
        _os.path.normpath(caminho_raw)
        if _os.path.isabs(caminho_raw)
        else _os.path.normpath(_os.path.join(raiz, caminho_raw))
    )
    resultado = host.open_path(caminho_abs)
    from _NUCLEO_.contratos import CapabilityUnavailable

    if isinstance(resultado, CapabilityUnavailable):
        host.show_status(resultado.message, timeout_ms=5000, error=True)



# ── Cores e fontes vindas do _CONFIGURA_ — sem hardcode ───────────────────────
# ── Cores e fontes — lidas do thema.json via tema_global() ───────────────────
from CONFIGURA_.gerenciador_tema import tema_global as _tema_global
from CONFIGURA_ import (
    IA_FONTE_TEXTO  as _F_TEXTO_PAD,   # fallback — use _f_texto()/_f_meta() etc.
    IA_FONTE_META   as _F_META_PAD,
    IA_FONTE_CODIGO as _F_CODIGO_PAD,
    IA_FONTE_INPUT  as _F_INPUT_PAD,
    IA_FONTE_MONO,
    IA_FONTE_MONO_FALLBACK,
    TODAS_BORDAS,
    IA_COR_MAUVE,
    IA_COR_MAUVE_DIM,
    IA_COR_SUBTEXT0,
    IA_COR_CRUST,
    IA_COR_VERDE_BG,
    IA_COR_GREEN_DIM,
    IA_COR_SURF0 as IA_COR_SURF0,
    IA_COR_OVER0,
    IA_COR_RED,
    IA_COR_GREEN,
    IA_COR_GOLD,
)

# ── Fontes dinâmicas — lidas do config a cada chamada para respeitar
#    mudanças feitas em Configurações → IA sem reiniciar ────────────────────
def _f_base() -> int:
    try:
        from CONFIGURA_.gerenciador_configurar import config_global
        return int(config_global().obter("painel_ia", "tamanho_fonte", _F_TEXTO_PAD))
    except Exception:
        return _F_TEXTO_PAD

def _f_texto()  -> int: return _f_base()
def _f_meta()   -> int: return max(7, _f_base() - 2)
def _f_codigo() -> int: return _f_base()
def _f_input()  -> int: return _f_base() + 1

def _ia_cor(chave: str, fallback: str) -> str:
    return _tema_global().dados().get("painel_ia", {}).get(chave, fallback)

def _cores():
    ia = _tema_global().dados().get("painel_ia", {})
    i  = _tema_global().dados().get("interface", {})

    return {

        "BG":    ia.get("fundo",               "#000000"),
        "BG2":   ia.get("fundo_cabecalho",      "#0d0d0d"),
        "SURF0": ia.get("fundo_mensagem_usuario","#1a1a2e"),
        "SURF1": ia.get("borda",                "#1a1a1a"),
        "OVER0": ia.get("texto_fraco",          "#888888"),
        "TEXT":  ia.get("texto",                "#e0e0e0"),
        "BLUE":  ia.get("texto_destaque",       "#4a90d9"),
        "GREEN": i.get("texto_destaque",        "#4ec994"),
        "RED":   i.get("borda_foco",            "#e74c3c"),
        "GOLD":  ia.get("texto_destaque",       "#4a90d9"),
    }

# Leitura inicial — usada em tempo de construção dos widgets
_c     = _cores()
_BG    = _c["BG"]
_BG2   = _c["BG2"]
_SURF0 = _c["SURF0"]
_SURF1 = _c["SURF1"]
_OVER0 = _c["OVER0"]
_TEXT  = _c["TEXT"]
_BLUE  = _c["BLUE"]
_GREEN = _c["GREEN"]
_RED   = _c["RED"]
_GOLD  = _c["GOLD"]
# ── Markdown simples ──────────────────────────────────────────────────────────

def _md_to_html(texto: str) -> str:
    """Converte markdown básico para HTML simples."""
    c = _cores()
    _gold, _blue = c["GOLD"], c["BLUE"]
    _fundo_cod = _ia_cor("fundo_codigo", IA_COR_CRUST)
    # Escapa HTML
    texto = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # ### Títulos → negrito colorido
    texto = re.sub(r"^#{1,3}\s+(.+)$", r'<b style="color:%s">\1</b>' % _gold, texto, flags=re.MULTILINE)
    # **negrito**
    texto = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto)
    # *itálico*
    texto = re.sub(r"\*(.+?)\*", r"<i>\1</i>", texto)
    # `inline code`
    texto = re.sub(r"`(.+?)`", r'<code style="background:%s;color:%s;padding:1px 4px;border-radius:3px;">\1</code>' % (_fundo_cod, _blue), texto)
    # Lista numerada: "1. item" → bullet
    texto = re.sub(r"^\d+\.\s+", "• ", texto, flags=re.MULTILINE)
    # Lista com -
    texto = re.sub(r"^[-*]\s+", "• ", texto, flags=re.MULTILINE)
    # Caminhos de arquivo/pasta → links clicáveis
    # Usa / no href para evitar problemas com \ em URLs; os.path.normpath
    # reconverte para o separador certo na hora do clique.
    texto = _RE_CAMINHO_HEN.sub(
        lambda m: (
            f'<a href="hen-abrir://{m.group(1).replace(chr(92), "/")}"'
            f' style="color:{_blue};text-decoration:none;">{m.group(1)}</a>'
        ),
        texto,
    )
    # Quebras de linha
    texto = texto.replace("\n", "<br>")

    return texto

# ── Voz ───────────────────────────────────────────────────────────────────────

# ── Voz ───────────────────────────────────────────────────────────────────────

import threading as _threading

class _GravadorWorker(QObject):
    """Fica gravando até parar() ser chamado. Emite wav_pronto com os bytes."""
    wav_pronto = Signal(bytes)
    erro       = Signal(str)

    def __init__(self):
        super().__init__()
        self._parar = _threading.Event()

    def parar(self):
        self._parar.set()

    def rodar(self):
        log.info("ias.py", "_GravadorWorker.rodar", f"Metodo={_RECORD_METHOD}")
        if not _VOZ:
            self.erro.emit(
                "Microfone indisponível.\n"
                "Instale: pip install sounddevice numpy"
            )

            return

        try:
            wav = self._gravar()
            if wav:
                self.wav_pronto.emit(wav)
            else:
                self.erro.emit("Nenhum áudio captado.")
        except Exception as e:
            self.erro.emit(str(e))

    def _gravar(self) -> bytes | None:
        if _RECORD_METHOD == "sounddevice":

            return self._gravar_sd()

        if _RECORD_METHOD == "pyaudio":

            return self._gravar_pyaudio()

        return None

    def _gravar_sd(self) -> bytes | None:
        CHUNK = int(_SAMPLE_RATE * 0.1)
        buf = []
        with _sd.InputStream(samplerate=_SAMPLE_RATE, channels=1,
                             dtype="int16", blocksize=CHUNK) as s:
            while not self._parar.is_set():
                bloco, _ = s.read(CHUNK)
                buf.append(bloco.copy())
        if not buf:

            return None

        audio = _np.concatenate(buf, axis=0)
        out = io.BytesIO()
        with wave.open(out, "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2)
            wf.setframerate(_SAMPLE_RATE)
            wf.writeframes(audio.tobytes())

        return out.getvalue()

    def _gravar_pyaudio(self) -> bytes | None:
        import pyaudio
        CHUNK = 1024
        p = pyaudio.PyAudio()
        stream = p.open(format=pyaudio.paInt16, channels=1,
                        rate=_SAMPLE_RATE, input=True, frames_per_buffer=CHUNK)
        buf = []
        try:
            while not self._parar.is_set():
                buf.append(stream.read(CHUNK, exception_on_overflow=False))
        finally:
            stream.stop_stream(); stream.close(); p.terminate()
        if not buf:

            return None

        pcm = b"".join(buf)
        out = io.BytesIO()
        with wave.open(out, "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2)
            wf.setframerate(_SAMPLE_RATE)
            wf.writeframes(pcm)

        return out.getvalue()

class _TranscreverWorker(QObject):
    texto_pronto = Signal(str)
    erro         = Signal(str)
    finalizado   = Signal()

    def __init__(self, wav: bytes):
        super().__init__()
        self._wav = wav

    def rodar(self):
        log.info("ias.py", "_TranscreverWorker", f"WAV={len(self._wav)} bytes")
        try:
            from faster_whisper import WhisperModel
            import tempfile, os
            # Salva WAV temporário
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(self._wav)
                tmp = f.name

            model = WhisperModel("tiny", device="cpu", compute_type="int8")
            segments, _ = model.transcribe(tmp, language="pt")
            texto = " ".join(s.text for s in segments).strip()
            os.unlink(tmp)

            if texto:
                self.texto_pronto.emit(texto)
            else:
                self.erro.emit("Não entendi. Tente novamente.")
        except Exception as e:
            self.erro.emit(str(e))
        finally:
            self.finalizado.emit()

# ── Bloco de código (compacto) ────────────────────────────────────────────────

# ── Pill de protocolo interno — colapsável ────────────────────────────────────

class _PillProtocolo(QWidget):
    """Mini pill colapsável para blocos HEN-* na resposta da IA.
    Substitui os blocos brutos que antes poluíam o chat."""

    # Nomes mdi — lidos via icone_tema() do tema ativo (sem emoji, sem hardcode de cor)
    _MDI = {
        "CRIAR":   "mdi.file-plus-outline",
        "EDITAR":  "mdi.pencil-outline",
        "PATCH":   "mdi.content-cut",
        "DELETAR": "mdi.delete-outline",
        "LER":     "mdi.file-search",
        "LISTAR":  "mdi.folder-open-outline",
        "RUN":     "mdi.play-circle-outline",
        "GIT":     "mdi.source-branch-plus",
        "PIP":     "mdi.lightning-bolt",
        "DEL":     "mdi.delete-forever-outline",
        "EXEC":    "mdi.code-tags",
    }

    def __init__(self, bloco: str, parent=None):
        super().__init__(parent)
        self._bloco     = bloco.strip()
        self._expandido = False
        self._detalhe   = None
        self._btn       = None
        self._build()

    def _build(self):
        from COMPARTILHADO_.UTILITARIOS.icones import icone_tema

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 1, 0, 1)
        lay.setSpacing(0)

        # Parse da primeira linha: "HEN-CRIAR: utils/formatters.py"
        linha  = self._bloco.splitlines()[0]
        partes = linha.split(":", 2)
        cmd    = partes[0].replace("HEN-", "").strip() if len(partes) >= 1 else "?"
        arg    = partes[1].strip()                       if len(partes) >= 2 else ""
        eh_ml  = len(self._bloco.splitlines()) > 1

        hdr = QFrame()
        hdr.setStyleSheet("background:transparent; border:none;")
        hl  = QHBoxLayout(hdr)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)

        # Ícone mdi via icone_tema — cor do tema, sem emoji
        mdi_nome = self._MDI.get(cmd, "mdi.cog")
        lbl_ic = QLabel()
        try:
            lbl_ic.setPixmap(icone_tema(mdi_nome).pixmap(12, 12))
            lbl_ic.setFixedSize(14, 14)
            lbl_ic.setStyleSheet("background:transparent;")
        except Exception:
            lbl_ic.setText("·")
            lbl_ic.setStyleSheet(f"color:{_OVER0}55; font-size:9px; background:transparent;")
        hl.addWidget(lbl_ic)

        lbl_tx = QLabel(f"{cmd.lower()}: {arg}")
        lbl_tx.setStyleSheet(
            f"color:{_OVER0}55; font-size:{_f_meta()}px; background:transparent;"
        )
        hl.addWidget(lbl_tx, 1)

        if eh_ml:
            self._btn = QPushButton("▸")
            self._btn.setFixedSize(14, 14)
            self._btn.setCursor(Qt.PointingHandCursor)
            self._btn.setStyleSheet(f"""
                QPushButton {{ background:transparent; color:{_OVER0}33;
                    border:none; font-size:8px; padding:0; }}
                QPushButton:hover {{ color:{_OVER0}; }}
            """)
            self._btn.clicked.connect(self._toggle)
            hl.addWidget(self._btn)

        lay.addWidget(hdr)

        if eh_ml:
            self._detalhe = QLabel(self._bloco)
            self._detalhe.setTextFormat(Qt.PlainText)
            self._detalhe.setWordWrap(True)
            self._detalhe.setStyleSheet(
                f"color:{_OVER0}55; font-size:{_f_meta()}px; "
                f"font-family:monospace; background:transparent; "
                f"border-left:1px solid {_OVER0}22; padding-left:6px; margin-top:2px;"
            )
            self._detalhe.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self._detalhe.setVisible(False)
            lay.addWidget(self._detalhe)

    def _toggle(self):
        self._expandido = not self._expandido
        if self._detalhe:
            self._detalhe.setVisible(self._expandido)
        if self._btn:
            self._btn.setText("▾" if self._expandido else "▸")


# ── Pill de ferramenta HEN-* com ciclo de vida ───────────────────────────────

class _PillFerramenta(QWidget):
    """Pill de ferramenta HEN-* com ciclo: rodando (spinner) → ok (fecha) / erro (fica).

    Uso:
        pill = chat.iniciar_ferramenta("RUN", "python main.py")
        # ... executa a operação ...
        pill.concluir(ok=True, resumo="código 0")          # fecha após 400 ms
        pill.concluir(ok=False, resumo="erro", detalhe=tb) # fica aberto
        pill.adicionar_linha(linha)                         # acumula output (GIT)
    """

    _MDI = {
        "CRIAR":   "mdi.file-plus-outline",
        "EDITAR":  "mdi.pencil-outline",
        "PATCH":   "mdi.content-cut",
        "DELETAR": "mdi.delete-outline",
        "LER":     "mdi.file-search",
        "LISTAR":  "mdi.folder-open-outline",
        "RUN":     "mdi.play-circle-outline",
        "PWSH":    "mdi.powershell",
        "GIT":     "mdi.source-branch-plus",
        "PIP":     "mdi.lightning-bolt",
        "DEL":     "mdi.delete-forever-outline",
        "EXEC":    "mdi.code-tags",
    }
    _SPINNER = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
    abrir_arquivo_solicitado = Signal(str)

    def __init__(self, cmd: str, arg: str, parent=None):
        super().__init__(parent)
        self._cmd      = cmd.upper()
        self._arg      = arg.strip()
        self._linhas:  list[str] = []
        self._aberto   = True
        self._frame_sp = 0
        self._timer_sp: QTimer | None = None
        self._lbl_st:  QLabel | None = None
        self._lbl_det: QLabel | None = None
        self._btn_tog: QLabel | None = None
        self._build()
        self._iniciar_spinner()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 1, 20, 1)
        lay.setSpacing(0)

        row = QFrame()
        row.setStyleSheet("background:transparent; border:none;")
        row.setCursor(Qt.PointingHandCursor)
        row.mousePressEvent = lambda _e: self._clicar()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 2, 0, 2)
        rl.setSpacing(5)

        # Ícone mdi — específico por protocolo
        mdi_nome = self._MDI.get(self._cmd, "mdi.cog")
        lbl_ic = QLabel()
        try:
            lbl_ic.setPixmap(icone_tema(mdi_nome).pixmap(14, 14))
            lbl_ic.setFixedSize(16, 16)
        except Exception:
            lbl_ic.setText("·")
            lbl_ic.setFixedSize(12, 16)
        lbl_ic.setStyleSheet("background:transparent;")
        rl.addWidget(lbl_ic)

        # "cmd: arg" — arg truncado se longo
        arg_d = (self._arg[:44] + "…") if len(self._arg) > 44 else self._arg
        lbl_cmd = QLabel(f"{self._cmd.lower()}: {arg_d}")
        lbl_cmd.setStyleSheet(
            f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent;"
        )
        rl.addWidget(lbl_cmd, 1)

        # Spinner / ✓ / ✗ — atualizado em concluir()
        self._lbl_st = QLabel(self._SPINNER[0])
        self._lbl_st.setFixedWidth(14)
        self._lbl_st.setStyleSheet(
            f"color:{_BLUE}; font-size:{_f_meta()}px; background:transparent;"
        )
        rl.addWidget(self._lbl_st)

        # Seta expand/colapsar (oculta até ter detalhe)
        self._btn_tog = QLabel("▾")
        self._btn_tog.setFixedWidth(10)
        self._btn_tog.setStyleSheet(
            f"color:{_OVER0}55; font-size:9px; background:transparent;"
        )
        self._btn_tog.setVisible(False)
        rl.addWidget(self._btn_tog)

        lay.addWidget(row)

        # Área de detalhe expansível
        self._lbl_det = QLabel()
        self._lbl_det.setTextFormat(Qt.PlainText)
        self._lbl_det.setWordWrap(True)
        self._lbl_det.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._lbl_det.setStyleSheet(
            f"color:{_OVER0}77; font-size:{_f_meta()}px; "
            "font-family:monospace; background:transparent; "
            f"border-left:1px solid {_OVER0}22; padding-left:8px; margin-top:2px;"
        )
        self._lbl_det.setVisible(False)
        lay.addWidget(self._lbl_det)

    def _iniciar_spinner(self):
        self._timer_sp = QTimer(self)
        self._timer_sp.setInterval(100)
        self._timer_sp.timeout.connect(self._tick)
        self._timer_sp.start()

    def _tick(self):
        if self._lbl_st:
            self._frame_sp = (self._frame_sp + 1) % len(self._SPINNER)
            self._lbl_st.setText(self._SPINNER[self._frame_sp])

    def adicionar_linha(self, linha: str):
        """Acumula linha de output (ex: saída do git) na área de detalhe."""
        if not linha.strip():
            return
        self._linhas.append(linha.rstrip())
        if self._lbl_det:
            self._lbl_det.setText("\n".join(self._linhas[-30:]))
            self._lbl_det.setVisible(self._aberto)
        if self._btn_tog:
            self._btn_tog.setVisible(True)

    def concluir(self, ok: bool, resumo: str = "", detalhe: str = ""):
        """Finaliza a pill: para o spinner, marca ok/erro e fecha se sucesso."""
        # Para o spinner
        if self._timer_sp:
            try:
                self._timer_sp.stop()
            except RuntimeError:
                pass
            self._timer_sp = None

        # Ícone de resultado
        if self._lbl_st:
            try:
                if ok:
                    self._lbl_st.setText("✓")
                    self._lbl_st.setStyleSheet(
                        f"color:{_GREEN}; font-size:{_f_meta()}px; background:transparent;"
                    )
                else:
                    self._lbl_st.setText("✗")
                    self._lbl_st.setStyleSheet(
                        f"color:{_RED}; font-size:{_f_meta()}px; background:transparent;"
                    )
            except RuntimeError:
                return

        # Acrescenta detalhe se fornecido
        if detalhe:
            self._linhas.append(detalhe)

        if self._linhas and self._lbl_det:
            try:
                self._lbl_det.setText("\n".join(self._linhas[-30:]))
                if self._btn_tog:
                    self._btn_tog.setVisible(True)
                if not ok:
                    # Erro → expande para mostrar o problema
                    self._lbl_det.setVisible(True)
                    self._aberto = True
                    if self._btn_tog:
                        self._btn_tog.setText("▾")
            except RuntimeError:
                return

        # ok → fecha após 400 ms; erro → fica aberto
        if ok:
            QTimer.singleShot(400, self._fechar)

    def _fechar(self):
        try:
            self._aberto = False
            if self._lbl_det:
                self._lbl_det.setVisible(False)
            if self._btn_tog:
                self._btn_tog.setText("▸")
        except RuntimeError:
            pass

    def _toggle(self):
        if not self._linhas:
            return
        self._aberto = not self._aberto
        try:
            if self._lbl_det:
                self._lbl_det.setVisible(self._aberto)
            if self._btn_tog:
                self._btn_tog.setVisible(True)
                self._btn_tog.setText("▾" if self._aberto else "▸")
        except RuntimeError:
            pass

    def _clicar(self) -> None:
        if self._cmd in {"CRIAR", "EDITAR", "PATCH", "LER"}:
            self.abrir_arquivo_solicitado.emit(self._arg)
        else:
            self._toggle()


# ── Handle de ferramenta para _BarraStatus ────────────────────────────────────

class _FerramHandle:
    """Handle para uma operação (ferramenta HEN-*) gerenciada pela _BarraStatus.
    Compatível com a API de _PillFerramenta."""

    def __init__(self, cmd: str, arg: str,
                 lbl_ic2: "QLabel",
                 lbl_st:  "QLabel",
                 det_lay: "QVBoxLayout",
                 barra:   "_BarraStatus"):
        self._cmd     = cmd
        self._arg     = arg
        self._lbl_ic2 = lbl_ic2   # ícone tiny na linha 2
        self._lbl_st  = lbl_st    # indicador ○/✓/✗ no painel expandido
        self._det_lay = det_lay   # sublayout para detalhe textual
        self._barra   = barra
        self._linhas: list[str] = []
        self._sp_on   = True
        self._timer   = QTimer()
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self):
        self._sp_on = not self._sp_on
        try:
            cor = _BLUE if self._sp_on else _SURF1
            self._lbl_st.setStyleSheet(
                f"color:{cor}; font-size:{_f_meta()}px; background:transparent;"
            )
        except RuntimeError:
            self._timer.stop()

    def adicionar_linha(self, linha: str):
        if linha.strip():
            self._linhas.append(linha.rstrip())

    def concluir(self, ok: bool, resumo: str = "", detalhe: str = ""):
        try:
            if self._timer.isActive():
                self._timer.stop()
        except RuntimeError:
            pass
        cor = _GREEN if ok else _RED
        try:
            self._lbl_st.setText("✓" if ok else "✗")
            self._lbl_st.setStyleSheet(
                f"color:{cor}; font-size:{_f_meta()}px; background:transparent;"
            )
            self._lbl_ic2.setStyleSheet(
                f"background:transparent; border-bottom:1px solid {cor}44;"
            )
        except RuntimeError:
            pass
        linhas = self._linhas[:]
        if detalhe:
            linhas.append(detalhe)
        if linhas:
            try:
                txt_lbl = QLabel("\n".join(linhas[-20:]))
                txt_lbl.setWordWrap(True)
                txt_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
                txt_lbl.setStyleSheet(
                    f"color:{_OVER0}55; font-size:{_f_meta()}px;"
                    " font-family:monospace; background:transparent;"
                    f" border-left:1px solid {_OVER0}22; padding-left:6px;"
                )
                self._det_lay.addWidget(txt_lbl)
                if not ok:
                    self._barra._expandir()
            except RuntimeError:
                pass


# ── Barra de status consolidada do ciclo de resposta ─────────────────────────

class _BarraStatus(QFrame):
    """
    Bloco de status consolidado do ciclo de resposta da IA.

    Linha 1:  [nome_ia bold]  [acao]  [○ spinner]   →  depois:  [nome_ia bold]  [pill concluido]
    Linha 2:  [icone ferr1][icone ferr2]  [icone ag1]  [v / ^]
    Painel:   lista expansivel de operacoes (icone + label + checkmark + detalhe)
    """
    _MDI_AG = {
        "planejador": "mdi.head-cog-outline",
        "critico":    "mdi.magnify",
        "hen":       "mdi.comment-question-outline",
    }

    def __init__(self, nome_ia: str, parent=None):
        super().__init__(parent)
        self._nome_ia    = nome_ia
        self._finalizado = False
        self._expandido  = False
        self._sp_on      = True
        self._handles:   list = []
        self._ic2_count  = 0
        self._build()
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._tick_spin)
        self._timer.start()

    def _build(self):
        self.setStyleSheet("QFrame { background:transparent; border:none; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 3, 6, 2)
        lay.setSpacing(2)

        # ── Linha única: [nome · ação ○] [icons agentes/ferramentas] [∨] ─
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)

        self._lbl_nome = QLabel(self._nome_ia)
        self._lbl_nome.setStyleSheet(
            f"color:{_OVER0}; font-size:{_f_texto()}px;"
            " font-weight:bold; background:transparent;"
        )
        row.addWidget(self._lbl_nome)

        self._lbl_acao = QLabel("aguardando")
        self._lbl_acao.setStyleSheet(
            f"color:{_OVER0}55; font-size:{_f_meta()}px; background:transparent;"
        )
        row.addWidget(self._lbl_acao)

        self._lbl_spin = QLabel("\u25cb")
        self._lbl_spin.setStyleSheet(
            f"color:{_BLUE}; font-size:8px; background:transparent;"
        )
        row.addWidget(self._lbl_spin)

        # Pill "concluído" — substitui spinner quando finalizar()
        self._pill_ok = QLabel("conclu\u00eddo")
        self._pill_ok.setStyleSheet(
            f"color:{_OVER0}44; font-size:{_f_meta()}px; background:{_SURF0};"
            " border-radius:4px; padding:1px 5px;"
        )
        self._pill_ok.setVisible(False)
        row.addWidget(self._pill_ok)

        # Ícones de agentes e ferramentas (acumulam em tempo real)
        self._ic2_lay = QHBoxLayout()
        self._ic2_lay.setSpacing(3)
        self._ic2_lay.setContentsMargins(8, 0, 0, 0)   # recuo visual entre texto e ícones
        row.addLayout(self._ic2_lay)

        row.addStretch()

        # Seta expandir/colapsar painel de detalhes — sempre à direita
        self._btn_exp = QPushButton("\u2228")
        self._btn_exp.setFixedSize(16, 14)
        self._btn_exp.setFocusPolicy(Qt.NoFocus)
        self._btn_exp.setCursor(Qt.PointingHandCursor)
        self._btn_exp.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_OVER0}33;
                border:none; font-size:10px; padding:0;
            }}
            QPushButton:hover {{ color:{_OVER0}; }}
        """)
        self._btn_exp.clicked.connect(self._toggle_exp)
        row.addWidget(self._btn_exp)

        lay.addLayout(row)

        # ── Painel de detalhes expansível ─────────────────────────────────
        self._painel = QFrame()
        self._painel.setStyleSheet(
            f"QFrame {{ background:{_SURF0}; border:none; border-radius:4px; margin:1px 0; }}"
        )
        self._painel.setVisible(False)
        self._det_lay = QVBoxLayout(self._painel)
        self._det_lay.setContentsMargins(6, 4, 6, 4)
        self._det_lay.setSpacing(4)
        lay.addWidget(self._painel)

    # ── API publica ───────────────────────────────────────────────────────

    def set_status(self, texto: str):
        try:
            self._lbl_acao.setText(texto)
        except RuntimeError:
            pass

    def adicionar_ferramenta(self, cmd: str, arg: str) -> "_FerramHandle":
        """Adiciona icone na linha2 + linha no painel. Retorna handle compativel com _PillFerramenta."""
        cmd_up  = cmd.upper()
        mdi_nome = _PillFerramenta._MDI.get(cmd_up, "mdi.cog")
        arg_d   = (arg[:50] + "\u2026") if len(arg) > 50 else arg
        label   = f"{cmd_up.lower()}: {arg_d}"
        lbl_ic2          = self._novo_ic2(mdi_nome, label)
        lbl_st, det_lay  = self._nova_linha_painel(mdi_nome, label, finalizado=False)
        h = _FerramHandle(cmd_up, arg, lbl_ic2, lbl_st, det_lay, self)
        self._handles.append(h)
        return h

    def adicionar_agente(self, nome: str, verbo: str, texto: str):
        """Adiciona icone de agente na linha2 + linha no painel (pre-concluida)."""
        nome_lc  = nome.lower()
        mdi_nome = next(
            (v for k, v in self._MDI_AG.items() if k in nome_lc),
            "mdi.robot-outline"
        )
        label   = f"{nome}: {verbo}"
        self._novo_ic2(mdi_nome, label)
        _, det_lay = self._nova_linha_painel(mdi_nome, label, finalizado=True)
        if texto:
            try:
                t_lbl = QLabel(texto[:300])
                t_lbl.setWordWrap(True)
                t_lbl.setStyleSheet(
                    f"color:{_OVER0}44; font-size:{_f_meta()}px; background:transparent;"
                )
                det_lay.addWidget(t_lbl)
            except RuntimeError:
                pass

    def finalizar(self):
        if self._finalizado:
            return
        self._finalizado = True
        try:
            self._timer.stop()
            self._lbl_spin.setVisible(False)
            # _lbl_acao permanece visível — ação + pill "concluído" ficam juntos
            self._pill_ok.setVisible(True)
        except RuntimeError:
            pass

    def _expandir(self):
        """Expande o painel (chamado em erros de ferramenta)."""
        if not self._expandido:
            self._expandido = True
            try:
                self._painel.setVisible(self._det_lay.count() > 0)
                self._btn_exp.setText("\u2227")
            except RuntimeError:
                pass

    # ── Internos ──────────────────────────────────────────────────────────

    def _novo_ic2(self, mdi_nome: str, tooltip: str) -> "QLabel":
        lbl = QLabel()
        try:
            lbl.setPixmap(icone_tema(mdi_nome).pixmap(13, 13))
        except Exception:
            lbl.setText("\u00b7")
            lbl.setStyleSheet(f"color:{_OVER0}55; font-size:9px; background:transparent;")
        lbl.setFixedSize(15, 15)
        lbl.setStyleSheet("background:transparent;")
        lbl.setToolTip(tooltip)
        try:
            self._ic2_lay.addWidget(lbl)
            self._ic2_count += 1
        except RuntimeError:
            pass
        return lbl

    def _nova_linha_painel(self, mdi_nome: str, label: str, finalizado: bool
                           ) -> "tuple[QLabel, QVBoxLayout]":
        """Cria linha de operacao no painel expandido."""
        row = QFrame()
        row.setStyleSheet("QFrame { background:transparent; border:none; }")
        rl = QVBoxLayout(row)
        rl.setContentsMargins(0, 1, 0, 1)
        rl.setSpacing(1)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(5)

        ic = QLabel()
        try:
            ic.setPixmap(icone_tema(mdi_nome).pixmap(13, 13))
        except Exception:
            ic.setText("\u00b7")
            ic.setStyleSheet(f"color:{_OVER0}55; font-size:9px; background:transparent;")
        ic.setFixedSize(15, 15)
        ic.setStyleSheet("background:transparent;")
        top.addWidget(ic)

        lbl_tx = QLabel(label)
        lbl_tx.setStyleSheet(
            f"color:{_OVER0}88; font-size:{_f_meta()}px; background:transparent;"
        )
        top.addWidget(lbl_tx, 1)

        lbl_st = QLabel("\u2713" if finalizado else "\u25cb")
        lbl_st.setFixedWidth(14)
        lbl_st.setStyleSheet(
            f"color:{(_GREEN if finalizado else _BLUE)};"
            f" font-size:{_f_meta()}px; background:transparent;"
        )
        top.addWidget(lbl_st)
        rl.addLayout(top)

        det_sub = QVBoxLayout()
        det_sub.setContentsMargins(20, 0, 0, 0)
        det_sub.setSpacing(0)
        rl.addLayout(det_sub)

        try:
            self._det_lay.addWidget(row)
        except RuntimeError:
            pass
        return lbl_st, det_sub

    def _tick_spin(self):
        if self._finalizado:
            self._timer.stop()
            return
        self._sp_on = not self._sp_on
        try:
            cor = _BLUE if self._sp_on else _SURF1
            self._lbl_spin.setStyleSheet(
                f"color:{cor}; font-size:8px; background:transparent;"
            )
        except RuntimeError:
            self._timer.stop()

    def _toggle_exp(self):
        self._expandido = not self._expandido
        has_content = self._det_lay.count() > 0
        try:
            self._painel.setVisible(self._expandido and has_content)
            self._btn_exp.setText("\u2227" if self._expandido else "\u2228")
        except RuntimeError:
            pass


class _BlocoCode(QFrame):
    def __init__(self, lang: str, code: str, parent=None):
        super().__init__(parent)
        self.code = code.strip()
        self._build(lang)

    # ⚠️  função grande (71 linhas)
    def _build(self, lang):
        self.setStyleSheet(f"""
            QFrame {{
                background:#11111b; border-radius:5px;
                border:1px solid {TODAS_BORDAS}; margin:3px 0;
            }}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Header compacto
        hdr = QFrame()
        hdr.setFixedHeight(22)
        hdr.setStyleSheet(f"background:{_SURF0}; border-radius:5px 5px 0 0; border:1px solid {TODAS_BORDAS};")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(8, 0, 6, 0)
        hl.setSpacing(4)

        dot_row = QHBoxLayout()
        dot_row.setSpacing(3)
        dot_row.setContentsMargins(0,0,0,0)
        for cor in [_RED, _GOLD, _GREEN]:
            d = QLabel()
            d.setFixedSize(6, 6)
            d.setStyleSheet(f"background:{cor}; border-radius:3px; border:1px solid {TODAS_BORDAS};")
            dot_row.addWidget(d)
        hl.addLayout(dot_row)

        lbl = QLabel(lang or "código")
        lbl.setStyleSheet(f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent; border:1px solid {TODAS_BORDAS};")
        hl.addWidget(lbl)
        hl.addStretch()

        self.btn = QPushButton("copiar")
        self.btn.setFixedHeight(14)
        self.btn.setCursor(Qt.PointingHandCursor)
        self.btn.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_OVER0};
                border:1px solid {TODAS_BORDAS}; font-size:{_f_meta()}px; padding:0 4px;
            }}
            QPushButton:hover {{ color:{_BLUE}; }}
        """)
        self.btn.clicked.connect(self._copiar)
        hl.addWidget(self.btn)
        lay.addWidget(hdr)

        n_linhas = self.code.count("\n") + 1
        altura = max(n_linhas * 17 + 20, 48)

        te = QTextEdit()
        te.setReadOnly(True)
        te.setPlainText(self.code)
        te.setStyleSheet(f"""
            QTextEdit {{
                background:transparent; border:1px solid {TODAS_BORDAS};
                color:{_TEXT};
                font-family:"{IA_FONTE_MONO}","{IA_FONTE_MONO_FALLBACK}",monospace;
                font-size:{_f_codigo()}px; padding:6px 10px;
            }}
        """)
        te.setFixedHeight(altura)
        te.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        te.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(te)
        try:
            from .ias_highlighter import CodeHighlighter
            CodeHighlighter(te.document(), lang or "python")
        except ImportError:
            pass

    def _copiar(self):
        QApplication.clipboard().setText(self.code)
        self.btn.setText("✓ copiado")
        self.btn.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_GREEN};
                border:1px solid {TODAS_BORDAS}; font-size:{_f_meta()}px; padding:0 4px;
            }}
        """)
        QTimer.singleShot(1800, self._reset_btn)

    def _reset_btn(self):
        self.btn.setText("copiar")
        self.btn.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_OVER0};
                border:1px solid {TODAS_BORDAS}; font-size:{_f_meta()}px; padding:0 4px;
            }}
            QPushButton:hover {{ color:{_BLUE}; }}
        """)

# ── Bolha ─────────────────────────────────────────────────────────────────────

class _Bolha(QWidget): # 💡 nome_ia_opc = Literal["IA"] ← defina os valores válidos
    def __init__(self, role: str, texto: str, nome_ia: str = "IA", parent=None):
        super().__init__(parent)
        self.role     = role
        self.texto    = texto
        self._nome_ia = nome_ia  # nome do provedor ativo
        self._build()

    def _titulo_resposta(self) -> str:
        """Extrai o primeiro heading Markdown ou primeira linha útil do texto.
        Usado no cabeçalho da bolha da IA no lugar do nome do provedor (que já
        aparece na _BarraStatus acima), para que o bloco tenha título descritivo
        ao ser minimizado."""
        import re as _re
        _RE_HEn = _re.compile(r"```hen-\w[^`]*```", _re.S | _re.I)
        # Remove blocos de protocolo antes de analisar
        limpo = _RE_HEn.sub("", self.texto)
        for linha in limpo.splitlines():
            linha = linha.strip()
            if not linha:
                continue
            if linha.startswith("```"):
                continue
            # Heading markdown (# Título)
            if linha.startswith("#"):
                titulo = linha.lstrip("#").strip()
                if titulo:
                    return (titulo[:90] + "…") if len(titulo) > 90 else titulo
            # Primeira linha de texto livre
            if len(linha) > 2:
                return (linha[:90] + "…") if len(linha) > 90 else linha
        return ""   # sem título: cabeçalho ficará só com os botões

    def _build(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(8, 1, 8, 1)
        outer.setSpacing(0)

        if self.role in ("sistema", "salvo"):
            outer.setContentsMargins(12, 4, 12, 4)
            pill = QFrame()
            if self.role == "salvo":
                cor_bg  = _ia_cor("fundo_salvo", IA_COR_VERDE_BG)
                cor_brd = _GREEN
                texto_show = self.texto
                cor_txt = _GREEN
            else:
                cor_bg  = _SURF0
                cor_brd = _SURF1
                texto_show = self.texto
                cor_txt = _OVER0
            pill.setStyleSheet(
                f"background:{cor_bg}; border-radius:12px; border:1px solid {TODAS_BORDAS};")
            pl = QHBoxLayout(pill)
            pl.setContentsMargins(10, 5, 10, 5)
            lbl = QLabel(texto_show)
            lbl.setStyleSheet(f"color:{cor_txt}; font-size:{_f_meta()}px; background:transparent;")
            lbl.setWordWrap(True)
            pl.addWidget(lbl)
            outer.addStretch(1)
            outer.addWidget(pill, 4)
            outer.addStretch(1)

            return

        bubble = QFrame()
        bubble.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        if self.role == "user":
            outer.addStretch(1)
            self._user(bubble)
            outer.addWidget(bubble, 4)
            outer.addStretch(1)
        else:
            self._ia(bubble)
            outer.addWidget(bubble)

    def _user(self, b):
        b.setStyleSheet(f"""
            QFrame {{
                background:{_SURF0}; border-radius:10px;
                border-bottom-right-radius:2px;
                border:1px solid {TODAS_BORDAS};
            }}
        """)
        lay = QVBoxLayout(b)
        lay.setContentsMargins(10, 6, 10, 4)
        lay.setSpacing(2)
        self._conteudo(lay, self.texto, is_ia=False)

        # Botão copiar mensagem do usuário
        cp_row = QHBoxLayout()
        cp_row.setContentsMargins(0, 1, 0, 0)
        cp_row.addStretch()
        btn_cp = QToolButton()
        try:
            btn_cp.setIcon(icone_tema("mdi.content-copy"))
            btn_cp.setIconSize(QSize(11, 11))
        except Exception:
            btn_cp.setText("cp")
        btn_cp.setFixedSize(18, 15)
        btn_cp.setToolTip("Copiar mensagem")
        btn_cp.setCursor(Qt.PointingHandCursor)
        btn_cp.setStyleSheet(
            f"QToolButton {{ background:transparent; border:none; color:{_OVER0}; }}"
            f"QToolButton:hover {{ color:{_BLUE}; }}"
        )
        _texto_copia = self.texto
        btn_cp.clicked.connect(lambda: QApplication.clipboard().setText(_texto_copia))
        cp_row.addWidget(btn_cp)
        lay.addLayout(cp_row)

    def _ia(self, b):
        # Ghost style: sem fundo, só acento esquerdo fino (direção A+B)
        b.setStyleSheet(f"""
            QFrame {{
                background: transparent;
                border: none;
                border-left: 1px solid {_BLUE}44;
                margin: 0px 8px 0px 4px;
            }}
        """)
        lay = QVBoxLayout(b)
        lay.setContentsMargins(10, 3, 6, 3)
        lay.setSpacing(3)

        # ── Cabeçalho: título (só visível quando colapsado) + botões ────────
        # Quando aberto: o conteúdo já tem seu próprio heading — título some.
        # Quando fechado: título aparece como resumo do que foi feito.
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 2)
        hdr_row.setSpacing(6)

        _titulo = self._titulo_resposta()
        _lbl_titulo = QLabel(_titulo) if _titulo else None
        if _lbl_titulo:
            _lbl_titulo.setStyleSheet(
                f"color:{_OVER0}; font-size:{_f_meta()}px;"
                " background:transparent; font-style:italic;"
            )
            _lbl_titulo.setWordWrap(False)
            # O resumo permanece no cabeçalho nos dois estados. Assim o usuário
            # sempre sabe qual resposta está recolhida.
            _lbl_titulo.setVisible(True)
            hdr_row.addWidget(_lbl_titulo, 1)
        else:
            hdr_row.addStretch(1)

        # Botão minimizar — quase invisível, aparece no hover
        _minimizado = [False]
        btn_min = QToolButton()
        try:
            btn_min.setIcon(icone_tema("mdi.chevron-up"))
            btn_min.setIconSize(QSize(11, 11))
        except Exception:
            btn_min.setText("▲")
        btn_min.setFixedSize(18, 14)
        btn_min.setFocusPolicy(Qt.NoFocus)
        btn_min.setToolTip("Minimizar resposta")
        btn_min.setCursor(Qt.PointingHandCursor)
        btn_min.setStyleSheet(
            f"QToolButton {{ background:transparent; border:none; color:{_OVER0}22; }}"
            f"QToolButton:hover {{ color:{_OVER0}; }}"
        )
        hdr_row.addWidget(btn_min)

        # Botão copiar — quase invisível, aparece no hover
        btn_cp = QToolButton()
        try:
            btn_cp.setIcon(icone_tema("mdi.content-copy"))
            btn_cp.setIconSize(QSize(11, 11))
        except Exception:
            btn_cp.setText("cp")
        btn_cp.setFixedSize(18, 14)
        btn_cp.setFocusPolicy(Qt.NoFocus)
        btn_cp.setToolTip("Copiar resposta completa")
        btn_cp.setCursor(Qt.PointingHandCursor)
        btn_cp.setStyleSheet(
            f"QToolButton {{ background:transparent; border:none; color:{_OVER0}22; }}"
            f"QToolButton:hover {{ color:{_OVER0}; }}"
        )
        _texto_copia = self.texto
        btn_cp.clicked.connect(lambda: QApplication.clipboard().setText(_texto_copia))
        hdr_row.addWidget(btn_cp)
        lay.addLayout(hdr_row)

        # ── Área de conteúdo (colapsável) ────────────────────────────────────
        _area = QWidget()
        _area.setStyleSheet("background:transparent;")
        # Expanding horizontal: permite encolher quando o painel estreitar (sem cortar)
        _area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        _area_lay = QVBoxLayout(_area)
        _area_lay.setContentsMargins(0, 0, 0, 0)
        _area_lay.setSpacing(3)
        self._conteudo(_area_lay, self.texto, is_ia=True)
        lay.addWidget(_area)

        def _toggle_min():
            _minimizado[0] = not _minimizado[0]
            _area.setVisible(not _minimizado[0])
            try:
                if _minimizado[0]:
                    btn_min.setIcon(icone_tema("mdi.chevron-down"))
                    btn_min.setToolTip("Expandir resposta")
                else:
                    btn_min.setIcon(icone_tema("mdi.chevron-up"))
                    btn_min.setToolTip("Minimizar resposta")
            except Exception:
                btn_min.setText("▼" if _minimizado[0] else "▲")
            # setVisible() sozinho pode deixar o QFrame pai com a altura do
            # estado recolhido. Reativa toda a cadeia de layouts antes de
            # devolver o controle ao usuário.
            _area.updateGeometry()
            lay.invalidate()
            lay.activate()
            b.adjustSize()
            self.updateGeometry()
            self.adjustSize()
            _parent = self.parentWidget()
            if _parent is not None:
                _parent.updateGeometry()
                _parent.adjustSize()

        btn_min.clicked.connect(_toggle_min)

    def _conteudo(self, lay, texto, is_ia=False):
        """Renderiza o texto da resposta.
        Para bolhas da IA: blocos HEN-* são substituídos por _PillProtocolo
        colapsável em vez de exibidos como texto bruto."""
        _OCULTOS = frozenset({"memoria", "historico", "memory", "history",
                               "hen-patch", "patch"})

        if not is_ia:
            # Mensagem do usuário — texto puro
            self._render_trecho(lay, texto, is_ia=False, ocultos=_OCULTOS)
            return

        # Divide o texto em segmentos: texto normal ↔ bloco HEN-*
        segmentos = _RE_HEN_BLOCO.split(texto)
        # split() com grupo capturante devolve: [txt, bloco, txt, bloco, ..., txt]
        for idx, seg in enumerate(segmentos):
            if idx % 2 == 1:
                # Bloco de protocolo — mostra como pill colapsável
                if seg.strip():
                    lay.addWidget(_PillProtocolo(seg.strip()))
            else:
                # Texto normal — renderiza markdown / código
                self._render_trecho(lay, seg, is_ia=True, ocultos=_OCULTOS)

    def _render_trecho(self, lay, texto: str, is_ia: bool, ocultos: frozenset):
        """Renderiza um segmento de texto (markdown + blocos de código)."""
        partes = _RE_CODE.split(texto)
        i = 0
        while i < len(partes):
            if i % 3 == 0:
                txt = partes[i].strip()
                if txt:
                    if is_ia:
                        html = _md_to_html(txt)
                        lbl = QLabel(html)
                        lbl.setTextFormat(Qt.RichText)
                        lbl.setOpenExternalLinks(False)
                        lbl.setTextInteractionFlags(
                            Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse
                        )
                        lbl.linkActivated.connect(
                            lambda url, w=lbl: _abrir_caminho_hen(url, w)
                        )
                    else:
                        lbl = QLabel(txt)
                        lbl.setTextFormat(Qt.PlainText)
                        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
                    lbl.setStyleSheet(
                        f"color:{_TEXT}; font-size:{_f_texto()}px; background:transparent;"
                    )
                    lbl.setWordWrap(True)
                    lay.addWidget(lbl)
            elif i % 3 == 2:
                lang = partes[i - 1].strip().lower()
                code = partes[i]
                if code.strip() and lang not in ocultos:
                    lay.addWidget(_BlocoCode(lang, code))
            i += 1

# ── Bolha de sistema — colapsável para mensagens de agente ────────────────────

class _BolhaSistema(QWidget):
    """Mensagem de sistema com suporte a colapso para passos de agente."""

    _AGENTE = ("planejando", "plano pronto", "revisando", "cr\u00edtico", "revis\u00e3o", "aprovado", "planer")
    # Resultados de ferramentas HEn-* também começam colapsados
    _FERRAMENTA = ("hen-ler:", "hen-listar:", "hen-run:", "hen-criar:",
                   "hen-editar:", "hen-patch:", "hen-exec", "hen-git:",
                   "hen-pip:", "hen-del:", "hen-deletar:")

    def __init__(self, texto: str, parent=None):
        super().__init__(parent)
        self._texto   = texto
        self._aberto  = not self._deve_colapsar(texto)
        self._tem_mais = len(texto.split("\n")) > 1 or len(texto) > 72
        _diag(
            "_BolhaSistema.__init__",
            f"entrada | chars={len(texto)} linhas={len(texto.splitlines())}",
        )
        self._build()
        _diag("_BolhaSistema.__init__", "saída após _build")

    def _deve_colapsar(self, t: str) -> bool:
        tl = t.lower()
        return (any(tag in tl for tag in self._AGENTE)
                or any(tl.startswith(tag) for tag in self._FERRAMENTA))

    def _icone_chave(self) -> str:
        t = self._texto.lower()
        if any(x in t for x in ("erro", "falhou", "\u274c")):           return "mdi.alert-circle"
        if any(x in t for x in ("aprovado", "pronto", "\u2705")):        return "mdi.check-circle"
        if any(x in t for x in ("revisando", "cr\u00edtico", "\U0001f50d")): return "mdi.magnify"
        if any(x in t for x in ("planejando", "plano", "\U0001f9e0")):   return "mdi.head-cog"
        if any(x in t for x in ("\u26a0", "aviso", "incompleto")):       return "mdi.alert"

        return "mdi.information"

    def _cor_acento(self) -> str:
        t = self._texto.lower()
        if any(x in t for x in ("erro", "falhou", "\u274c", "incorreto")): return _RED
        if any(x in t for x in ("aprovado", "pronto", "\u2705")):           return _GREEN
        if any(x in t for x in ("\u26a0", "aviso", "incompleto", "ressalvas")): return _GOLD

        return _OVER0

    def _build(self):
        # Linha plana sem card — ponto colorido + texto resumo + seta colapsável
        _diag("_BolhaSistema._build", "fronteira 01 — antes de QVBoxLayout")
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 1, 20, 1)
        main.setSpacing(0)

        cor_ac = self._cor_acento()
        _diag("_BolhaSistema._build", f"fronteira 02 — cor={cor_ac}")

        row = QFrame()
        row.setStyleSheet("background:transparent; border:none;")
        rl  = QHBoxLayout(row)
        rl.setContentsMargins(0, 2, 0, 2)
        rl.setSpacing(5)

        # Ponto colorido no lugar do ícone pesado
        dot = QLabel("●")
        dot.setStyleSheet(
            f"color:{cor_ac}; font-size:6px; background:transparent;"
        )
        rl.addWidget(dot)

        resumo = self._texto.split("\n")[0].strip()[:80]
        lbl_hdr = QLabel(resumo)
        lbl_hdr.setStyleSheet(
            f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent;"
        )
        rl.addWidget(lbl_hdr, 1)
        _diag("_BolhaSistema._build", "fronteira 03 — cabeçalho criado")

        if self._tem_mais:
            self._btn_exp = QLabel("▾" if self._aberto else "▸")
            self._btn_exp.setStyleSheet(
                f"color:{_OVER0}55; font-size:9px; background:transparent;"
            )
            rl.addWidget(self._btn_exp)
            row.setCursor(Qt.PointingHandCursor)
            row.mousePressEvent = lambda _e: self._toggle()

        main.addWidget(row)

        # ── Corpo expandível (indentado, sem card) ──────────────────────────
        if self._tem_mais:
            resto = "\n".join(self._texto.split("\n")[1:]).strip()
            self._corpo = QLabel(resto)
            self._corpo.setStyleSheet(
                f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent;"
            )
            self._corpo.setWordWrap(True)
            self._corpo.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self._corpo.setContentsMargins(11, 0, 0, 2)
            self._corpo.setVisible(self._aberto)
            main.addWidget(self._corpo)
        _diag(
            "_BolhaSistema._build",
            f"fronteira 04 — concluído | expandível={self._tem_mais}",
        )

    def _toggle(self):
        self._aberto = not self._aberto
        self._corpo.setVisible(self._aberto)
        self._btn_exp.setText("\u25be" if self._aberto else "\u25b8")

# ── Streaming ─────────────────────────────────────────────────────────────────

class _BolhaStream(QFrame):
    """Area de texto de streaming — status e animacao ficam na _BarraStatus."""

    def __init__(self, nome_ia: str = "IA", parent=None):
        super().__init__(parent)
        self._buf     = ""
        self._nome_ia = nome_ia
        self._render_pendente = False
        self._build()
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(50)
        self._render_timer.timeout.connect(self._render)

    def _build(self):
        self.setStyleSheet(f"""
            QFrame {{
                background: transparent;
                border: none;
                border-left: 1px solid {_BLUE}44;
                margin: 0px 8px 0px 4px;
            }}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 3, 14, 3)
        lay.setSpacing(0)

        self._lbl = QLabel()
        self._lbl.setStyleSheet(
            f"color:{_TEXT}; font-size:{_f_texto()}px; background:transparent;"
        )
        self._lbl.setWordWrap(True)
        self._lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self._lbl)

    def add(self, delta: str):
        self._buf += delta
        if not self._render_pendente:
            self._render_pendente = True
            self._render_timer.start()

    def _render(self):
        self._render_pendente = False
        try:
            vis = re.sub(r"```[\s\S]*?```", "[c\u00f3digo]", self._buf)
            vis = _md_to_html(vis)
            self._lbl.setTextFormat(Qt.RichText)
            self._lbl.setText(vis + "\u258c")
        except RuntimeError:
            pass

    def set_status(self, texto: str):
        """Compatibilidade — status vai para _BarraStatus."""
        pass

    def buffer(self):
        return self._buf

    def flush(self):
        """Renderiza o último fragmento antes de transformar o stream em bolha."""
        try:
            self._render_timer.stop()
        except RuntimeError:
            pass
        self._render_pendente = False
        self._render()

# ── BolhaAgente — pill colapsável de IA auxiliar (planejador / crítico) ──────

class _BolhaAgente(QWidget):
    """Pill colapsável de IA auxiliar (planejador/crítico). Alinhada à direita."""

    def __init__(self, nome: str, verbo: str, texto: str, parent=None):
        super().__init__(parent)
        self._nome      = nome
        self._verbo     = verbo
        self._texto     = texto
        self._expandido = False
        self._build()

    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ── Pill header ───────────────────────────────────────────────────────
        self._barra = QFrame()
        self._barra.setFixedHeight(22)
        self._barra.setStyleSheet("QFrame { background:transparent; border:none; }")
        bl = QHBoxLayout(self._barra)
        bl.setContentsMargins(6, 0, 4, 0)
        bl.setSpacing(4)

        lbl_gem = QLabel("◆")
        lbl_gem.setStyleSheet(
            f"color:{IA_COR_MAUVE}b3; font-size:7px; background:transparent;"
        )
        bl.addWidget(lbl_gem)

        lbl_nome = QLabel(self._nome)
        lbl_nome.setStyleSheet(
            f"color:{IA_COR_MAUVE}b3; font-size:{_f_meta()}px;"
            " font-weight:bold; background:transparent;"
        )
        bl.addWidget(lbl_nome)

        sep = QLabel("·")
        sep.setStyleSheet(
            f"color:{_OVER0}33; font-size:{_f_meta()}px; background:transparent;"
        )
        bl.addWidget(sep)

        lbl_verbo = QLabel(self._verbo)
        lbl_verbo.setStyleSheet(
            f"color:{_OVER0}88; font-size:{_f_meta()}px; background:transparent;"
        )
        bl.addWidget(lbl_verbo)
        bl.addStretch()

        self._btn_toggle = QPushButton("▸")
        self._btn_toggle.setFixedSize(16, 16)
        self._btn_toggle.setCursor(Qt.PointingHandCursor)
        self._btn_toggle.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_OVER0}55;
                border:none; font-size:9px; padding:0;
            }}
            QPushButton:hover {{ color:{IA_COR_MAUVE}; }}
        """)
        self._btn_toggle.clicked.connect(self._toggle)
        bl.addWidget(self._btn_toggle)
        lay.addWidget(self._barra)

        # ── Accordion (oculto por padrão) ─────────────────────────────────────
        self._painel = QFrame()
        self._painel.setStyleSheet(f"""
            QFrame {{
                background:transparent;
                border:none;
                border-left:1px solid {IA_COR_MAUVE}30;
                padding-left:6px;
            }}
        """)
        self._painel.setVisible(False)
        pl = QVBoxLayout(self._painel)
        pl.setContentsMargins(6, 4, 0, 4)
        pl.setSpacing(0)

        txt = QTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(self._texto)
        txt.setStyleSheet(f"""
            QTextEdit {{
                background:transparent; border:none;
                color:{_TEXT}88; font-size:{_f_meta()}px;
            }}
        """)
        txt.setMinimumHeight(48)
        txt.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        txt.document().setDocumentMargin(0)
        pl.addWidget(txt)
        lay.addWidget(self._painel)

    def _toggle(self):
        self._expandido = not self._expandido
        self._painel.setVisible(self._expandido)
        self._btn_toggle.setText("▾" if self._expandido else "▸")

# ── Bolha hen? (popup flutuante no canto inferior do chat) ───────────────────

class _BolhaHen(QWidget):
    """Popup flutuante com análise crítica do hen?. Aparece no canto inferior do chat."""
    enviar_solicitado = Signal(str)
    fechado           = Signal()

    _VER = {
        "correto":               (IA_COR_GREEN, IA_COR_GREEN + "15"),
        "correto com ressalvas": (IA_COR_GOLD,  IA_COR_GOLD  + "15"),
        "incorreto":             (IA_COR_RED,   IA_COR_RED   + "15"),
    }

    def __init__(self, analise: str, parent=None):
        super().__init__(parent)
        self._analise   = analise
        self._expandido = False         # pill começa colapsada — clique ▸ para expandir
        self._sugestoes: list = []
        self._build()

    def _parse(self, texto: str) -> dict:
        resultado = {"veredicto": "", "pontos": [], "sugestoes": []}
        bloco = None
        for linha in texto.splitlines():
            l = linha.strip()
            if l.lower().startswith("veredicto:"):
                resultado["veredicto"] = l.split(":", 1)[1].strip().lower()
            elif "pontos cr" in l.lower():
                bloco = "pontos"
            elif "sugest" in l.lower():
                bloco = "sugestoes"
            elif bloco:
                # O modelo pode devolver listas com "-", "*", "•" ou numeração.
                # Aceitar todos esses formatos evita um accordion aparentemente
                # vazio quando a análise está correta, mas usa outro bullet.
                item = re.match(r"^(?:[-*•‣▪◦]|\d+[.)])\s+(.*)$", l)
                conteudo = item.group(1).strip() if item else ""
                if conteudo:
                    resultado[bloco].append(conteudo)

        return resultado

    def _build(self):
        from PySide6.QtWidgets import QCheckBox
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        dados   = self._parse(self._analise)
        ver_key = dados["veredicto"]
        cor_txt, _ = self._VER.get(ver_key, (IA_COR_SUBTEXT0, IA_COR_SURF0 + "15"))

        # ── Cabeçalho flat (sem fundo, sem borda visível) ────────────────────
        self._barra = QFrame()
        self._barra.setFixedHeight(22)
        self._barra.setCursor(Qt.PointingHandCursor)
        self._barra.setStyleSheet("QFrame { background:transparent; border:none; }")
        bl = QHBoxLayout(self._barra)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(5)

        lbl_nome = QLabel("hen?")
        lbl_nome.installEventFilter(self)
        lbl_nome.setStyleSheet(
            f"color:{IA_COR_MAUVE}88; font-size:{_f_meta()}px;"
            " font-weight:bold; background:transparent;"
        )
        bl.addWidget(lbl_nome)

        sep = QLabel("·")
        sep.installEventFilter(self)
        sep.setStyleSheet(
            f"color:{_OVER0}33; font-size:{_f_meta()}px; background:transparent;"
        )
        bl.addWidget(sep)

        self._lbl_ver = QLabel(ver_key if ver_key else "—")
        self._lbl_ver.installEventFilter(self)
        self._lbl_ver.setStyleSheet(
            f"color:{cor_txt}99; font-size:{_f_meta()}px; background:transparent;"
        )
        bl.addWidget(self._lbl_ver)
        bl.addStretch()

        # Seta de expand/colapso
        self._btn_toggle = QPushButton("▸")
        self._btn_toggle.setFixedSize(16, 16)
        self._btn_toggle.setCursor(Qt.PointingHandCursor)
        self._btn_toggle.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_OVER0}55;
                border:none; font-size:9px; padding:0;
            }}
            QPushButton:hover {{ color:{IA_COR_MAUVE}; }}
        """)
        self._btn_toggle.clicked.connect(self._toggle)
        bl.addWidget(self._btn_toggle)

        btn_fechar = QPushButton("✕")
        btn_fechar.setCursor(Qt.PointingHandCursor)
        btn_fechar.setFixedSize(14, 14)
        btn_fechar.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{_OVER0}33;
                border:none; font-size:8px; font-weight:bold; padding:0;
            }}
            QPushButton:hover {{ color:{IA_COR_RED}; }}
        """)
        btn_fechar.clicked.connect(self._fechar)
        bl.addWidget(btn_fechar)
        lay.addWidget(self._barra)
        self._barra.installEventFilter(self)

        # ── Accordion (oculto por padrão) — sem card, acento esquerdo fino ──
        self._painel = QFrame()
        self._painel.setStyleSheet(f"""
            QFrame {{
                background:transparent;
                border:none;
                border-left:1px solid {IA_COR_MAUVE}30;
                padding-left:6px;
            }}
        """)
        self._painel.setVisible(False)
        pl = QVBoxLayout(self._painel)
        pl.setContentsMargins(6, 4, 0, 4)
        pl.setSpacing(3)

        if dados["pontos"]:
            lbl_pontos = QLabel("Pontos críticos")
            lbl_pontos.setStyleSheet(
                f"color:{IA_COR_GOLD}99; font-size:{_f_meta()}px;"
                " background:transparent; font-weight:bold;"
            )
            pl.addWidget(lbl_pontos)
            for ponto in dados["pontos"]:
                lbl_ponto = QLabel(f"• {ponto}")
                lbl_ponto.setWordWrap(True)
                lbl_ponto.setSizePolicy(
                    QSizePolicy.Expanding, QSizePolicy.Preferred
                )
                lbl_ponto.setStyleSheet(
                    f"color:{_TEXT}88; font-size:{_f_meta()}px;"
                    " background:transparent;"
                )
                pl.addWidget(lbl_ponto)

        if dados["sugestoes"]:
            lbl_sugestoes = QLabel("Sugestões")
            lbl_sugestoes.setStyleSheet(
                f"color:{IA_COR_MAUVE}99; font-size:{_f_meta()}px;"
                " background:transparent; font-weight:bold;"
            )
            pl.addWidget(lbl_sugestoes)
            for sug in dados["sugestoes"]:
                row = QWidget()
                row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
                row_lay = QHBoxLayout(row)
                row_lay.setContentsMargins(0, 0, 0, 0)
                row_lay.setSpacing(4)

                cb = QCheckBox()
                cb.setFixedSize(14, 14)
                cb.setToolTip(sug)
                cb.setStyleSheet(f"""
                    QCheckBox {{
                        background:transparent;
                    }}
                    QCheckBox::indicator {{
                        width:8px; height:8px;
                        border:1px solid {_OVER0}44; border-radius:1px;
                        background:transparent;
                    }}
                    QCheckBox::indicator:checked {{
                        background:{IA_COR_MAUVE}; border-color:{IA_COR_MAUVE};
                    }}
                """)
                lbl_sug = QLabel(sug)
                lbl_sug.setWordWrap(True)
                lbl_sug.setSizePolicy(
                    QSizePolicy.Expanding, QSizePolicy.Preferred
                )
                lbl_sug.setStyleSheet(
                    f"color:{_TEXT}88; font-size:{_f_meta()}px;"
                    " background:transparent;"
                )
                row_lay.addWidget(cb, 0, Qt.AlignTop)
                row_lay.addWidget(lbl_sug, 1)
                pl.addWidget(row)
                self._sugestoes.append((cb, sug))

        # Botão enviar — texto simples, sem borda
        self._btn_enviar = QPushButton("→ enviar para a IA")
        self._btn_enviar.setCursor(Qt.PointingHandCursor)
        self._btn_enviar.setStyleSheet(f"""
            QPushButton {{
                background:transparent; color:{IA_COR_MAUVE}66;
                border:none;
                font-size:{_f_meta()}px; padding:1px 0;
            }}
            QPushButton:hover {{ color:{IA_COR_MAUVE}; }}
        """)
        self._btn_enviar.setEnabled(bool(self._sugestoes))
        self._btn_enviar.clicked.connect(self._enviar)
        pl.addWidget(self._btn_enviar)
        lay.addWidget(self._painel)

    def eventFilter(self, watched, event):
        """Permite abrir/fechar clicando na faixa, sem roubar os botões."""
        if watched in (self._barra, *self._barra.findChildren(QLabel)):
            if event.type() == QEvent.MouseButtonRelease:
                if event.button() == Qt.LeftButton:
                    self._toggle()
                    return True
        return super().eventFilter(watched, event)

    def _toggle(self):
        self._expandido = not self._expandido
        self._painel.setVisible(self._expandido)
        self._btn_toggle.setText("▾" if self._expandido else "▸")
        self.updateGeometry()

    def _fechar(self):
        self.fechado.emit()
        self.hide()

    def _enviar(self):
        selecionadas = [t for cb, t in self._sugestoes if cb.isChecked()]
        if not selecionadas:

            return

        self.enviar_solicitado.emit("\n".join(f"- {s}" for s in selecionadas))
        self._toggle()

# ── BolhaPip — botão de instalação rápida ────────────────────────────────────

class _BolhaPip(QFrame):
    """Widget no chat para instalar pacote pip com um clique."""
    instalar = Signal(str)

    def __init__(self, pacote: str, parent=None):
        super().__init__(parent)
        self._pacote = pacote
        self.setStyleSheet(f"""
            QFrame {{
                background:{_SURF0}; border-radius:6px;
                border:1px solid {TODAS_BORDAS}; margin:2px 6px;
            }}
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)
        ico = QLabel()
        try:
            ico.setPixmap(icone_tema("mdi.lightning-bolt").pixmap(14, 14))
            ico.setFixedSize(16, 16)
        except Exception:
            ico.setText("pip")
            ico.setStyleSheet(
                f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent;"
            )
        ico.setStyleSheet("background:transparent;")
        lay.addWidget(ico)
        lbl = QLabel(f"Instalar <b>{pacote}</b>?")
        lbl.setStyleSheet(f"color:{_TEXT}; font-size:{_f_texto()}px; background:transparent;")
        lay.addWidget(lbl, 1)
        btn = QPushButton(f"pip install {pacote}")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setStyleSheet(f"""
            QPushButton {{
                background:{IA_COR_GREEN}; color:{_BG}; border:none;
                border-radius:4px; font-size:{_f_meta()}px;
                font-weight:bold; padding:3px 10px;
            }}
            QPushButton:hover {{ background:{IA_COR_GREEN_DIM}; }}
        """)
        btn.clicked.connect(lambda: self.instalar.emit(self._pacote))
        lay.addWidget(btn)

# ── Scroll ────────────────────────────────────────────────────────────────────

class _Scroll(QScrollArea):
    abrir_arquivo_solicitado = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(f"""
            QScrollArea {{ background:{_BG}; border:1px solid {TODAS_BORDAS}; }}
            QScrollBar:vertical {{ background:{_BG2}; width:3px; border:1px solid {TODAS_BORDAS}; }}
            QScrollBar::handle:vertical {{ background:{_SURF1}; border-radius:1px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
        """)
        self._cont = QWidget()
        self._cont.setStyleSheet(f"background:{_BG};")
        self._lay = QVBoxLayout(self._cont)
        self._lay.setContentsMargins(0, 8, 0, 8)
        self._lay.setSpacing(2)
        self._lay.addStretch()
        self.setWidget(self._cont)
        self._stream:     _BolhaStream | None = None
        self._status_bar: _BarraStatus | None = None
        # Um único disparo pendente evita que cada fragmento do streaming
        # crie três QTimers. Em respostas longas isso chegava a centenas de
        # timers ativos e deixava o loop da GUI sob pressão.
        self._fim_pendente = False

    def add(self, role, texto):
        inicio = time.perf_counter()
        _diag(
            "_Scroll.add",
            f"entrada | role={role!r} chars={len(str(texto))}"
            f" itens={self._lay.count()}",
        )
        if role == "pip":
            b = _BolhaPip(texto)
        elif role == "sistema":
            b = _BolhaSistema(texto)
        else:
            b = _Bolha(role, texto)
        _diag(
            "_Scroll.add",
            f"fronteira 01 — widget criado | tipo={type(b).__name__}",
        )
        self._lay.insertWidget(self._lay.count() - 1, b)
        _diag("_Scroll.add", "fronteira 02 — widget inserido no layout")
        self._fim()
        _diag(
            "_Scroll.add",
            f"saída | duração_ms={(time.perf_counter() - inicio) * 1000:.1f}",
        )

        return b

    def iniciar_ferramenta(self, cmd: str, arg: str):
        """Roteia para _BarraStatus ativa ou cria _PillFerramenta standalone."""
        if self._status_bar is not None and cmd.upper() not in {
            "CRIAR", "EDITAR", "PATCH", "LER"
        }:
            try:
                return self._status_bar.adicionar_ferramenta(cmd, arg)
            except RuntimeError:
                self._status_bar = None
        p = _PillFerramenta(cmd, arg)
        p.abrir_arquivo_solicitado.connect(
            self.abrir_arquivo_solicitado
        )
        self._lay.insertWidget(self._lay.count() - 1, p)
        self._fim()
        return p

    def start_stream(self, nome_ia: str = "IA"):
        # Barra de status (linha1 + linha2 + painel) fica acima do texto
        sb = _BarraStatus(nome_ia)
        self._status_bar = sb
        self._lay.insertWidget(self._lay.count() - 1, sb)
        # Area de texto de streaming abaixo da barra
        bs = _BolhaStream(nome_ia)
        self._stream = bs
        self._lay.insertWidget(self._lay.count() - 1, bs)
        self._fim()
        return bs

    def end_stream(self):
        if not self._stream:
            return
        if self._status_bar is not None:
            try:
                self._status_bar.finalizar()
            except RuntimeError:
                self._status_bar = None
        self._stream.flush()
        texto   = self._stream.buffer()
        nome_ia = self._stream._nome_ia
        idx = self._lay.indexOf(self._stream)
        self._lay.removeWidget(self._stream)
        self._stream.deleteLater()
        self._stream = None
        b = _Bolha("assistant", texto, nome_ia)
        self._lay.insertWidget(idx, b)
        self._fim()

    def add_hen(self, analise: str) -> "_BolhaHen":
        """Adiciona widget hen? colapsavel apos o ultimo item do chat."""
        bh = _BolhaHen(analise)
        self._lay.insertWidget(self._lay.count() - 1, bh)
        self._fim()
        return bh

    def adicionar_agente_barra(self, nome: str, verbo: str, texto: str):
        """Roteia info de agente para _BarraStatus ativa ou cria _BolhaAgente standalone."""
        if self._status_bar is not None:
            try:
                self._status_bar.adicionar_agente(nome, verbo, texto)
                self._fim()
                return
            except RuntimeError:
                self._status_bar = None
        # fallback: pill standalone
        ba = _BolhaAgente(nome, verbo, texto)
        _vp_w = self.viewport().width()
        ba.setMaximumWidth(max(260, _vp_w - 24))
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(8, 1, 8, 1)
        row.addStretch(1)
        row.addWidget(ba)
        self._lay.insertWidget(self._lay.count() - 1, container)
        self._fim()

    def limpar(self):
        _diag("_Scroll.limpar", f"entrada | itens={self._lay.count()}")
        while self._lay.count() > 1:
            item = self._lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._stream     = None
        self._status_bar = None
        _diag("_Scroll.limpar", f"saída | itens={self._lay.count()}")

    def _fim(self):
        if self._fim_pendente:
            return
        self._fim_pendente = True
        QTimer.singleShot(80, self._rolar_fim)

    def _rolar_fim(self):
        self._fim_pendente = False
        try:
            barra = self.verticalScrollBar()
            barra.setValue(barra.maximum())
        except RuntimeError:
            # O painel pode estar sendo desmontado enquanto o timer ainda
            # está na fila de eventos da thread principal.
            pass

# ── Input ─────────────────────────────────────────────────────────────────────

class _Input(QTextEdit):
    enviar = Signal()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            if ev.modifiers() & Qt.ShiftModifier:
                super().keyPressEvent(ev)
            else:
                self.enviar.emit()
        else:
            super().keyPressEvent(ev)

# ── Chip de contexto (com ✕) ──────────────────────────────────────────────────

class _Chip(QFrame):
    removido = Signal(str)
    fixar_solicitado = Signal(str)

    def __init__(self, key: str, nome: str, parent=None, *, fixavel=False):
        super().__init__(parent)
        self.key = key
        self._fixavel = fixavel
        self._label = QLabel(nome)
        self._botao = QToolButton()
        self._aplicar_tema()
        self.setFixedHeight(24)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 1, 3, 1)
        lay.setSpacing(3)
        lay.addWidget(self._label)
        self._botao.setFixedSize(16, 16)
        self._botao.setText("+" if fixavel else "✕")
        self._botao.setToolTip(
            "Fixar contexto para a próxima mensagem"
            if fixavel else "Remover contexto"
        )
        self._botao.clicked.connect(
            lambda: (
                self.fixar_solicitado.emit(self.key)
                if self._fixavel else self.removido.emit(self.key)
            )
        )
        lay.addWidget(self._botao)

    def _aplicar_tema(self):
        self.setStyleSheet(f"""
            QFrame {{
                background:{_SURF0}; border-radius:8px;
                border:1px solid {TODAS_BORDAS};
            }}
        """)
        self._label.setStyleSheet(
            f"color:{_BLUE}; font-size:{_f_meta()}px; background:transparent;"
        )
        self._botao.setStyleSheet(f"""
            QToolButton {{
                color:{_OVER0}; background:transparent;
                border:none; font-size:10px;
            }}
            QToolButton:hover {{ color:{_BLUE if self._fixavel else _RED}; }}
        """)

    def atualizar_tema(self):
        self._aplicar_tema()

# ── Chip de arquivo do projeto (clicável, lista lateral) ──────────────────────

class _FileChip(QFrame):
    """Item de arquivo na lista do projeto (clique injeta no chat)."""
    clicado = Signal(str)

    def __init__(self, caminho: str, nome: str, parent=None):
        super().__init__(parent)
        self.caminho = caminho
        self.setCursor(Qt.PointingHandCursor)
        self._nome = nome
        self._base_style = f"""
            QFrame {{
                background:transparent; border-radius:4px;
                border:1px solid {TODAS_BORDAS};
            }}
            QFrame:hover {{
                background:{_SURF0};
            }}
        """
        self.setStyleSheet(self._base_style)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 3, 6, 3)
        lbl = QLabel(nome)
        lbl.setStyleSheet(f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent; border:1px solid {TODAS_BORDAS};")
        lbl.setObjectName("lbl")
        lay.addWidget(lbl)
        lay.addStretch()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.clicado.emit(self.caminho)
            self.setStyleSheet(f"""
                QFrame {{ background:{_SURF0}; border-radius:4px; border:1px solid {TODAS_BORDAS}; }}
            """)
            for lbl in self.findChildren(QLabel):
                lbl.setStyleSheet(f"color:{_BLUE}; font-size:{_f_meta()}px; background:transparent; border:1px solid {TODAS_BORDAS};")
            QTimer.singleShot(400, self._reset)
        super().mousePressEvent(ev)

    def _reset(self):
        self.setStyleSheet(self._base_style)
        for lbl in self.findChildren(QLabel):
            lbl.setStyleSheet(f"color:{_OVER0}; font-size:{_f_meta()}px; background:transparent; border:1px solid {TODAS_BORDAS};")

    def match(self, filtro: str) -> bool:
        return filtro.lower() in self._nome.lower()

    def setVisible(self, v):
        super().setVisible(v)

# ── Painel lateral de arquivos do projeto ─────────────────────────────────────

class _PainelArquivos(QFrame):
    arquivo_clicado = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background:{_BG2}; border-top:1px solid {TODAS_BORDAS};")
        self.setMaximumHeight(160)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 6)
        lay.setSpacing(4)

        hdr = QHBoxLayout()
        titulo = QLabel("ARQUIVOS DO PROJETO")
        titulo.setStyleSheet(f"color:{_OVER0}; font-size:{_f_meta()}px; letter-spacing:1px; background:transparent;")
        hdr.addWidget(titulo)
        hdr.addStretch()

        self._busca = QLineEdit()
        self._busca.setPlaceholderText("buscar…")
        self._busca.setFixedWidth(80)
        self._busca.setFixedHeight(16)
        self._busca.setStyleSheet(f"""
            QLineEdit {{
                background:{_SURF0}; border:1px solid {TODAS_BORDAS};
                border-radius:4px; padding:0 4px;
                color:{_TEXT}; font-size:{_f_meta()}px;
            }}
            QLineEdit:focus {{ border-color:{_BLUE}; }}
        """)
        self._busca.textChanged.connect(self._filtrar)
        hdr.addWidget(self._busca)
        lay.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(f"""
            QScrollArea {{ background:transparent; border:1px solid {TODAS_BORDAS}; }}
            QScrollBar:vertical {{ background:{_BG2}; width:3px; border:1px solid {TODAS_BORDAS}; }}
            QScrollBar::handle:vertical {{ background:{_SURF1}; border-radius:1px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
        """)
        self._lista = QWidget()
        self._lista.setStyleSheet("background:transparent;")
        self._lista_lay = QVBoxLayout(self._lista)
        self._lista_lay.setContentsMargins(0, 0, 0, 0)
        self._lista_lay.setSpacing(0)
        self._lista_lay.addStretch()
        scroll.setWidget(self._lista)
        lay.addWidget(scroll)

        self._chips: dict[str, _FileChip] = {}

    def carregar(self, arqs: dict[str, str]):
        for ch in self._chips.values():
            ch.deleteLater()
        self._chips.clear()
        while self._lista_lay.count() > 1:
            item = self._lista_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for caminho in sorted(arqs.keys()):
            nome = Path(caminho).name
            chip = _FileChip(caminho, nome)
            chip.clicado.connect(self.arquivo_clicado)
            self._lista_lay.insertWidget(self._lista_lay.count() - 1, chip)
            self._chips[caminho] = chip

    def _filtrar(self, texto: str):
        for caminho, chip in self._chips.items():
            chip.setVisible(chip.match(texto) if texto else True)

# ── PainelChat ────────────────────────────────────────────────────────────────

class PainelChat(QFrame):
    mensagem_enviada         = Signal(str)
    # Mantém texto e anexos no mesmo evento. Isso impede que o handler de
    # anexos inicie uma IA e o handler de mensagem inicie outra logo depois.
    mensagem_com_anexos      = Signal(str, list)
    mensagem_com_contextos   = Signal(str, list, list)
    arquivos_injetados       = Signal(list)
    arquivo_projeto_injetado = Signal(str)
    hen_enviar              = Signal(str)  # texto do hen? → vai pro chat como msg do usuário
    parar_ia                 = Signal()      # stop: interrompe o IAWorker ativo
    pip_install_solicitado   = Signal(str)  # nome do pacote a instalar
    hen_solicitado          = Signal()      # revisão manual da última resposta
    abrir_arquivo_solicitado = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("painel_chat")
        self._ouvindo             = False
        self._thread_voz          = None
        self._gravador            = None
        self._thread_transcrever  = None
        self._transcrever_worker  = None
        self._respondendo         = False
        self._pendentes: list[str]      = []
        self._ctx: dict[str, str]       = {}
        self._contextos_anexados: dict[str, dict] = {}
        self._contexto_sugerido: dict | None = None
        self._chip_sugerido: _Chip | None = None
        self._sequencia_contexto = 0
        self._stream: _BolhaStream | None = None
        self._arqs: dict[str, str]      = {}
        self.setAcceptDrops(True)
        self._build()
        self._scroll.abrir_arquivo_solicitado.connect(
            self.abrir_arquivo_solicitado
        )

    # ⚠️  função grande (101 linhas)
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Remove bordas cinzas do tema Qt Fusion em todos os QFrame filhos
        self.setStyleSheet("""
            QFrame#painel_chat { border: none; }
            QScrollArea { border: none; }
        """)

        self._scroll = _Scroll()
        lay.addWidget(self._scroll, 1)

        self._ctx_frame = QFrame()
        self._ctx_frame.setStyleSheet(f"background:{_BG2}; border:1px solid {TODAS_BORDAS};")
        _ctx_outer_lay = QVBoxLayout(self._ctx_frame)
        _ctx_outer_lay.setContentsMargins(0, 0, 0, 0)
        _ctx_outer_lay.setSpacing(0)
        self._ctx_scroll = QScrollArea()
        self._ctx_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._ctx_scroll.setWidgetResizable(True)
        self._ctx_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._ctx_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._ctx_scroll.setMaximumHeight(40)
        self._ctx_inner = QWidget()
        self._ctx_inner.setStyleSheet("background: transparent;")
        self._ctx_lay = QHBoxLayout(self._ctx_inner)
        self._ctx_lay.setContentsMargins(8, 3, 8, 3)
        self._ctx_lay.setSpacing(4)
        self._ctx_lay.addStretch(1)
        self._ctx_scroll.setWidget(self._ctx_inner)
        _ctx_outer_lay.addWidget(self._ctx_scroll)
        self._ctx_frame.setVisible(False)
        lay.addWidget(self._ctx_frame)

        # -- Input compacto: texto + barra de botoes num unico container
        row = QFrame()
        row.setObjectName("input_row")
        _if_d  = _tema_global().dados().get("interface", {})
        _ia_d  = _tema_global().dados().get("painel_ia", {})
        _inp_bg = _if_d.get("inputs", _ia_d.get("fundo_input", _SURF0))
        row.setStyleSheet(
            "QFrame#input_row {"
            f"  background:{_inp_bg};"
            f"  border:1px solid {TODAS_BORDAS};"
            "  border-radius:8px;"
            "}"
        )
        rv = QVBoxLayout(row)
        rv.setContentsMargins(6, 4, 6, 4)
        rv.setSpacing(2)

        self.le = _Input()
        self.le.setPlaceholderText("Mensagem…")
        self.le.setMinimumHeight(32)
        self.le.setMaximumHeight(96)
        self.le.setStyleSheet(
            "QTextEdit {"
            "  background:transparent; border:none;"
            "  padding:2px 4px;"
            f"  color:{_TEXT}; font-size:{_f_input()}px;"
            "}"
        )
        self.le.enviar.connect(self._enviar)
        rv.addWidget(self.le, 1)

        # -- barra interna de botoes (dentro do container)
        bbl = QHBoxLayout()
        bbl.setContentsMargins(0, 0, 0, 0)
        bbl.setSpacing(4)

        self.btn_anexar = QToolButton()
        self.btn_anexar.setIcon(icone_tema("fa5s.paperclip"))
        self.btn_anexar.setIconSize(QSize(14, 14))
        self.btn_anexar.setFixedSize(24, 24)
        self.btn_anexar.setToolTip("Adicionar arquivo ou imagem")
        self.btn_anexar.setStyleSheet(self._icon_style())
        self.btn_anexar.clicked.connect(self._sel_arquivo)

        # --- container de botões por categoria (preenchido em set_perguntas) ---
        self._cat_menus: dict = {}
        self._cat_btns: dict  = {}
        self._cat_container = QWidget()
        self._cat_layout    = QHBoxLayout(self._cat_container)
        self._cat_layout.setContentsMargins(0, 0, 0, 0)
        self._cat_layout.setSpacing(3)
        self._cat_container.setVisible(False)
        bbl.addWidget(self._cat_container)

        bbl.addStretch()

        self.btn_stop = QPushButton("■", self)  # parent=self evita top-level window (IMP-15)
        self.btn_stop.setFixedSize(24, 24)
        self.btn_stop.setCursor(Qt.PointingHandCursor)
        self.btn_stop.setToolTip("Parar a IA")
        self.btn_stop.setVisible(False)
        self.btn_stop.setStyleSheet(self._stop_style())
        self.btn_stop.clicked.connect(self.parar_ia)
        # btn_stop é movido para BarraLateralDireita por conectar_painel_ia()  (IMP-15)

        self.btn_mic = QToolButton()
        self.btn_mic.setIcon(icone_tema("fa5s.microphone"))
        self.btn_mic.setIconSize(QSize(14, 14))
        self.btn_mic.setFixedSize(24, 24)
        self.btn_mic.setToolTip("Gravar voz (Whisper)")
        self.btn_mic.setStyleSheet(self._icon_style())
        self.btn_mic.clicked.connect(self._toggle_voz)
        self.btn_hen = QToolButton()
        self.btn_hen.setIcon(icone_tema("mdi.robot-outline"))
        self.btn_hen.setIconSize(QSize(14, 14))
        self.btn_hen.setFixedSize(24, 24)
        self.btn_hen.setToolTip("Revisar a última resposta com Hen")
        self.btn_hen.setStyleSheet(self._icon_style())
        self.btn_hen.setEnabled(False)
        self.btn_hen.clicked.connect(self.hen_solicitado)
        bbl.addWidget(self.btn_anexar)
        bbl.addWidget(self.btn_mic)
        bbl.addWidget(self.btn_hen)

        rv.addLayout(bbl)

        lay.addWidget(row)

    # ⚠️  função grande (52 linhas)
    @staticmethod
    def _encerrar_thread(thread, timeout_ms: int = 1500) -> bool:
        """Encerra uma QThread sem destruir o objeto enquanto ela executa."""
        if thread is None or not thread.isRunning():
            return True
        thread.quit()
        if thread.wait(timeout_ms):
            return True
        # Último recurso para impedir que a aplicação fique presa ao sair.
        thread.terminate()
        return thread.wait(500)

    def _limpar_thread_voz(self):
        thread = self._thread_voz
        if thread is None:
            return
        self._encerrar_thread(thread)
        if self._thread_voz is thread:
            self._thread_voz = None
            self._gravador = None

    def _toggle_voz(self):
        global _VOZ, _sd, _np, _RECORD_METHOD

        if not _VOZ:
            from _NUCLEO_.contratos import CapabilityUnavailable

            host = getattr(self, "_intelligence_host", None)
            if host is None:
                resultado = CapabilityUnavailable(
                    "microphone",
                    "O host da aplicação não foi conectado ao painel de IA.",
                )
            else:
                resultado = host.prepare_shared_runtime(
                    (
                        ("numpy", "numpy==2.4.6"),
                        ("sounddevice", "sounddevice==0.5.5"),
                    )
                )
            if isinstance(resultado, CapabilityUnavailable):
                if host is not None:
                    host.show_status(resultado.message, 8000)
                self.append_mensagem("sistema", resultado.message)
                return

            # Ambos disponíveis — importa e ativa sem reiniciar a IDE
            try:
                import sounddevice as _sd_mod  # noqa: PLC0415
                import numpy as _np_mod        # noqa: PLC0415
                _sd            = _sd_mod
                _np            = _np_mod
                _RECORD_METHOD = "sounddevice"
                _VOZ           = True
                log.ok("ias.py", "_toggle_voz", "sounddevice + numpy ativados em runtime")
            except Exception as exc:
                log.erro("ias.py", "_toggle_voz",
                         f"falha ao ativar sounddevice após instalação: {exc}")

                return

        if not self._ouvindo:
            # ── Início da gravação ────────────────────────────────────────
            self._ouvindo = True
            self.btn_mic.setIcon(icone_tema("fa5s.stop"))
            self.btn_mic.setStyleSheet(self._mic_style_gravando())
            self.btn_mic.setToolTip("Parar gravação")
            log.info("ias.py", "_toggle_voz", f"VOZ={_VOZ} ouvindo={self._ouvindo}")
            self._gravador = _GravadorWorker()
            self._thread_voz = QThread(self)
            self._gravador.moveToThread(self._thread_voz)
            self._thread_voz.started.connect(self._gravador.rodar)
            self._thread_voz.finished.connect(self._gravador.deleteLater)
            self._gravador.wav_pronto.connect(self._on_wav_pronto)
            self._gravador.erro.connect(self._on_voz_erro)
            self._thread_voz.start()
        else:
            # ── Para gravação, dispara transcrição ────────────────────────
            self._ouvindo = False
            self.btn_mic.setEnabled(False)
            self.btn_mic.setIcon(icone_tema("fa5s.spinner"))
            self.btn_mic.setToolTip("Transcrevendo…")
            self._gravador.parar()

    def _on_wav_pronto(self, wav: bytes):
        """Gravação encerrada — dispara Whisper em thread separada."""
        self._limpar_thread_voz()
        log.info("ias.py", "_on_wav_pronto", f"WAV recebido: {len(wav)} bytes")
        self._transcrever_worker = _TranscreverWorker(wav)
        self._thread_transcrever = QThread(self)
        self._transcrever_worker.moveToThread(self._thread_transcrever)
        self._thread_transcrever.started.connect(self._transcrever_worker.rodar)
        self._transcrever_worker.texto_pronto.connect(self._on_voz_texto)
        self._transcrever_worker.erro.connect(self._on_voz_erro)
        self._transcrever_worker.finalizado.connect(self._thread_transcrever.quit)
        self._transcrever_worker.finalizado.connect(self._on_voz_fim)
        self._thread_transcrever.finished.connect(self._transcrever_worker.deleteLater)
        self._thread_transcrever.finished.connect(self._on_transcrever_thread_fim)
        self._thread_transcrever.start()

    def _mic_style_gravando(self):
        return f"""

            QToolButton {{
                background:#5a1a1a; border:1px solid {_RED};
                border-radius:6px; font-size:13px; color:{_RED};
            }}
        """

    def _on_voz_texto(self, texto: str):
        atual = self.le.toPlainText().strip()
        self.le.setPlainText((atual + " " + texto).strip())

    def _on_voz_erro(self, msg: str):
        self._scroll.add("sistema", f"Microfone: {msg}")

    def _on_voz_fim(self):
        self._ouvindo = False
        self.btn_mic.setEnabled(True)
        self.btn_mic.setIcon(icone_tema("fa5s.microphone"))
        self.btn_mic.setStyleSheet(self._icon_style())
        self.btn_mic.setToolTip("Gravar voz (Whisper)")

    def _on_transcrever_thread_fim(self):
        thread = self.sender()
        if thread is self._thread_transcrever:
            self._thread_transcrever = None
            self._transcrever_worker = None

    def closeEvent(self, event):
        """Finaliza workers de voz antes de o painel ser destruído."""
        if self._gravador is not None:
            self._gravador.parar()
        self._limpar_thread_voz()
        if self._thread_transcrever is not None:
            self._encerrar_thread(self._thread_transcrever, timeout_ms=3000)
            self._thread_transcrever = None
            self._transcrever_worker = None
        super().closeEvent(event)

    def _icon_style(self):
        return f"""

            QToolButton {{
                background:transparent; border:1px solid {TODAS_BORDAS};
                border-radius:6px; font-size:13px; color:{_TEXT};
            }}
            QToolButton:hover {{ background:{_SURF0}; }}
        """

    def _stop_style(self):
        return f"""

            QPushButton {{
                background:#5a1a1a; color:{_RED};
                border:1px solid {_RED}; border-radius:6px;
                font-size:11px; font-weight:bold;
            }}
            QPushButton:hover {{ background:#7a2020; }}
        """

    def _btn_perguntas_style(self):
        return (

            f"QToolButton {{"
            f"  background:{_SURF0}; color:{_OVER0};"
            f"  border:1px solid {TODAS_BORDAS}; border-radius:6px;"
            f"  font-size:11px; padding:0 6px;"
            f"}}"
            f"QToolButton:hover {{ border-color:{_BLUE}; color:{_TEXT}; }}"
        )

    def _menu_perguntas_style(self):
        return (

            f"QMenu {{"
            f"  background:{_BG2}; color:{_TEXT};"
            f"  border:1px solid {TODAS_BORDAS}; border-radius:6px;"
            f"  font-size:12px; padding:4px 0;"
            f"}}"
            f"QMenu::item {{ padding:5px 18px; }}"
            f"QMenu::item:selected {{ background:{_SURF0}; color:{_TEXT}; }}"
        )

    def _mostrar_menu_cat(self, menu, btn):
        """Abre o menu de uma categoria ACIMA do botão correspondente."""
        if not menu.actions():
            return
        pos_global = btn.mapToGlobal(QPoint(0, 0))
        menu_h = menu.sizeHint().height()
        menu.exec(QPoint(pos_global.x(), pos_global.y() - menu_h))

    # Mapa categoria → ícone mdi (fallback: mdi.label-outline)
    _ICONES_CATEGORIA = {
        "Análise":   "mdi.chart-bar",
        "Qualidade": "mdi.bug",
        "Extras":    "mdi.palette",
        "Projeto":   "mdi.folder-outline",
        "Código":    "mdi.code-tags",
    }

    def set_perguntas(self, perguntas: list):
        """Recria os botões de categoria a partir da lista de perguntas."""
        from .ias_perguntas import migrar_perguntas
        # remove widgets antigos
        while self._cat_layout.count():
            item = self._cat_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._cat_btns.clear()
        self._cat_menus.clear()

        items = migrar_perguntas(perguntas)

        # agrupa por categoria preservando a ordem de aparecimento
        grupos: dict = {}
        for pq in items:
            cat = (pq.get("categoria") or "Projeto").strip()
            grupos.setdefault(cat, []).append(pq)

        for cat, group_items in grupos.items():
            menu = QMenu(self)
            menu.setStyleSheet(self._menu_perguntas_style())
            for pq in group_items:
                label  = (pq.get("label")  or "").strip()
                prompt = (pq.get("prompt") or "").strip()
                if not prompt:
                    continue
                txt = label or prompt[:40]
                act = menu.addAction(txt)
                act.triggered.connect(lambda _, t=prompt: self._inserir_pergunta(t))
            if not menu.actions():
                continue
            btn = QToolButton()
            btn.setText(cat)
            btn.setIcon(icone_tema(self._ICONES_CATEGORIA.get(cat, "mdi.label-outline")))
            btn.setIconSize(QSize(14, 14))
            btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            btn.setFixedHeight(24)
            btn.setToolTip(f"Perguntas — {cat}")
            btn.setStyleSheet(self._btn_perguntas_style())
            btn.clicked.connect(lambda _, m=menu, b=btn: self._mostrar_menu_cat(m, b))
            self._cat_layout.addWidget(btn)
            self._cat_btns[cat] = btn
            self._cat_menus[cat] = menu

        self._cat_container.setVisible(bool(self._cat_btns))

    # ── Arquivos do projeto ───────────────────────────────────────────────────

    def _inserir_pergunta(self, texto: str):
        """Insere o texto da pergunta no input e foca o campo."""
        self.le.setPlainText(texto)
        self.le.setFocus()

    def inserir_mencao_arquivo(self, caminho: str, raiz: str | None = None):
        """Insere uma menção @caminho relativo do arquivo no prompt."""
        try:
            arquivo = Path(caminho).expanduser().resolve()
            base = Path(raiz).expanduser().resolve() if raiz else None
            mencao = (
                arquivo.relative_to(base).as_posix()
                if base is not None
                else arquivo.name
            )
        except (OSError, ValueError):
            mencao = Path(caminho).name

        atual = self.le.toPlainText().strip()
        texto = f"@{mencao}"
        self.le.setPlainText(f"{atual} {texto}".strip())
        self.le.setFocus()
        self.le.moveCursor(QTextCursor.MoveOperation.End)

    def carregar_arquivos_projeto(self, arqs: dict[str, str]):
        self._arqs = arqs

    def _on_file_chip(self, caminho: str):
        """Arquivo clicado: injeta no contexto e notifica o usuário."""
        nome = Path(caminho).name
        self.arquivo_projeto_injetado.emit(caminho)
        self._scroll.add("sistema", f"{nome} — injetado. O que quer saber?")

    def _atualizar_visibilidade_contexto(self):
        tem_chips = bool(self._ctx) or self._chip_sugerido is not None
        self._ctx_frame.setVisible(tem_chips)

    def _add_ctx(self, key: str, nome: str, contexto: dict | None = None):
        if key in self._ctx:
            return

        self._ctx[key] = nome
        if contexto is not None:
            self._contextos_anexados[key] = dict(contexto)
        chip = _Chip(key, nome)
        chip.removido.connect(self._rm_ctx)
        self._ctx_lay.insertWidget(self._ctx_lay.count() - 1, chip)
        self._atualizar_visibilidade_contexto()

    def adicionar_contexto_chat(self, contexto: dict) -> None:
        """Adiciona um anexo estruturado à próxima mensagem."""
        self._sequencia_contexto += 1
        chave = f"contexto-{self._sequencia_contexto}"
        titulo = str(contexto.get("titulo") or contexto.get("tipo") or "Contexto")
        self._add_ctx(chave, titulo, contexto)

    def atualizar_contexto_sugerido(self, contexto: dict | None) -> None:
        """Atualiza o chip não enviado do arquivo/trecho atualmente no editor."""
        novo = dict(contexto) if contexto else None
        if novo == self._contexto_sugerido:
            return
        self._contexto_sugerido = novo
        if self._chip_sugerido is not None:
            self._ctx_lay.removeWidget(self._chip_sugerido)
            self._chip_sugerido.deleteLater()
            self._chip_sugerido = None
        if novo is not None:
            chave = "sugestao-editor"
            titulo = str(novo.get("titulo") or "Arquivo ativo")
            chip = _Chip(chave, titulo, fixavel=True)
            chip.fixar_solicitado.connect(self._fixar_contexto_sugerido)
            self._ctx_lay.insertWidget(0, chip)
            self._chip_sugerido = chip
        self._atualizar_visibilidade_contexto()

    def _fixar_contexto_sugerido(self, chave: str) -> None:
        if chave != "sugestao-editor" or self._contexto_sugerido is None:
            return
        self._sequencia_contexto += 1
        anexo = dict(self._contexto_sugerido)
        self._add_ctx(f"contexto-{self._sequencia_contexto}", str(
            anexo.get("titulo") or "Arquivo ativo"
        ), anexo)

    def _rm_ctx(self, key: str):
        if key in self._ctx:
            del self._ctx[key]
        self._contextos_anexados.pop(key, None)
        if key in self._pendentes:
            self._pendentes.remove(key)
        for i in range(self._ctx_lay.count()):
            item = self._ctx_lay.itemAt(i)
            if item and item.widget() and isinstance(item.widget(), _Chip):
                if item.widget().key == key:
                    w = self._ctx_lay.takeAt(i).widget()
                    w.deleteLater()
                    break
        self._atualizar_visibilidade_contexto()

    def adicionar_contexto_externo(self, nome: str):
        self._add_ctx(nome, nome)

    # ── Envio ─────────────────────────────────────────────────────────────────

    def _enviar(self):
        texto = self.le.toPlainText().strip()
        if not texto:

            return

        # O campo permanece editável durante a resposta. A mensagem enviada
        # durante o processamento é enfileirada pelo PainelIA, sem bloquear o
        # rascunho e sem perder anexos.
        caminhos = list(self._pendentes)
        contextos = [dict(contexto) for contexto in self._contextos_anexados.values()]
        contextos.extend(
            {
                "tipo": "arquivo",
                "titulo": Path(caminho).name,
                "caminho": caminho,
            }
            for caminho in caminhos
        )
        self.le.clear()
        self._pendentes.clear()
        self.mensagem_com_anexos.emit(texto, caminhos)
        self.mensagem_com_contextos.emit(texto, [], contextos)
        self._contextos_anexados.clear()
        for chave in tuple(self._ctx):
            self._rm_ctx(chave)

    # ── Drag & Drop ───────────────────────────────────────────────────────────

    def dragEnterEvent(self, ev: QDragEnterEvent):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        for url in ev.mimeData().urls():
            if url.isLocalFile():
                c = url.toLocalFile()
                if c not in self._pendentes:
                    self._pendentes.append(c)
                    self._add_ctx(c, Path(c).name)

    def _sel_arquivo(self):
        # O QFileDialog nativo do Windows pode disparar access violation
        # enquanto workers concorrentes ainda estão respondendo. O botão é
        # desabilitado em set_digitando(), mas a guarda também cobre chamadas
        # programáticas e corridas de eventos já enfileirados.
        if self._respondendo:
            _diag(
                "_sel_arquivo",
                "seleção bloqueada enquanto a IA está respondendo",
            )
            return

        # IMP-11: lembra a ultima pasta usada para adicionar arquivos ao contexto da IA
        import os
        from PySide6.QtCore import QSettings
        _settings = QSettings("hen", "hen_IDE")
        _dir_inicial = _settings.value("ultima_pasta_abrir_ia", "")
        if getattr(self, "_arquivo_dialog", None) is not None:
            return

        dialog = QFileDialog(self, "Adicionar ao contexto", _dir_inicial)
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles)
        dialog.setNameFilter(
            "Todos os arquivos (*.*);;"
            "Código (*.py *.js *.ts *.html *.css *.json *.md *.txt *.yaml *.sh *.sql);;"
            "Imagens (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.svg)"
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._arquivo_dialog = dialog

        def adicionar(caminhos: list[str]) -> None:
            if caminhos:
                _settings.setValue(
                    "ultima_pasta_abrir_ia", os.path.dirname(caminhos[0])
                )
            for caminho in caminhos:
                if caminho not in self._pendentes:
                    self._pendentes.append(caminho)
                    self._add_ctx(caminho, Path(caminho).name)

        def liberar_referencia(_resultado: int) -> None:
            self._arquivo_dialog = None

        dialog.filesSelected.connect(adicionar)
        dialog.finished.connect(liberar_referencia)
        dialog.open()

    # ── API pública ───────────────────────────────────────────────────────────

    def iniciar_ferramenta(self, cmd: str, arg: str) -> "_PillFerramenta":
        """Abre pill HEN-* em estado rodando. Chame pill.concluir(ok, resumo) ao terminar."""
        return self._scroll.iniciar_ferramenta(cmd, arg)

    # 💡 nome_ia_opc = Literal["IA"] ← defina os valores válidos
    def append_mensagem(self, role: str, texto: str, nome_ia: str = "IA"):
        if role == "assistant" and not texto:
            self._stream = self._scroll.start_stream(nome_ia)  # propaga nome do provedor

            return

        self._scroll.add(role, texto)

    @Slot(str)
    def append_chunk(self, delta: str):
        if self._stream:
            try:
                self._stream.add(delta)
                self._scroll._fim()
            except RuntimeError:
                self._stream = None  # widget destruido, descarta stream

    @Slot(str)
    def add_pip_btn(self, pacote: str):
        """Adiciona botão de instalação rápida de pacote no chat."""
        w = self._scroll.add("pip", pacote)
        if w and hasattr(w, "instalar"):
            w.instalar.connect(self.pip_install_solicitado)

    @Slot(str)
    def set_status_agente(self, texto: str):
        """Atualiza o label de acao na _BarraStatus ativa."""
        sb = self._scroll._status_bar
        if sb is not None:
            try:
                sb.set_status(texto)
            except RuntimeError:
                pass

    @Slot(bool)
    def set_digitando(self, ativo: bool):
        if not ativo and self._stream:
            self._scroll.end_stream()
            self._stream = None
        self._respondendo = bool(ativo)
        self.btn_stop.setVisible(ativo)
        self.btn_anexar.setEnabled(not ativo)
        self.btn_anexar.setToolTip(
            "Aguarde a resposta terminar" if ativo
            else "Adicionar arquivo ou imagem"
        )
        # O prompt continua editável enquanto a IA responde. O bloqueio do
        # envio é tratado em _enviar() para preservar rascunhos e evitar que
        # uma mensagem seja perdida durante uma geração em andamento.
        self.le.setEnabled(True)

    # ⚠️  except genérico vazio
    def limpar(self):
        if self._stream is not None:
            try:
                self._scroll.end_stream()
            except Exception:
                pass
            self._stream = None
        self._scroll.limpar()
        self._ctx.clear()
        self._contextos_anexados.clear()
        to_del = []
        for i in range(self._ctx_lay.count()):
            item = self._ctx_lay.itemAt(i)
            if (
                item
                and item.widget()
                and isinstance(item.widget(), _Chip)
                and item.widget() is not self._chip_sugerido
            ):
                to_del.append(item.widget())
        for w in to_del:
            w.deleteLater()
        self._pendentes.clear()
        self._atualizar_visibilidade_contexto()

    def mostrar_boas_vindas(self, n: int, raiz: str):
        inicio = time.perf_counter()
        watchdog = _diag_watchdog_inicio()
        _diag(
            "PainelChat.mostrar_boas_vindas",
            f"entrada | arquivos={n} raiz={raiz!r}",
        )
        try:
            _diag(
                "PainelChat.mostrar_boas_vindas",
                "fronteira 01 — antes de limpar",
            )
            self._scroll.limpar()
            _diag(
                "PainelChat.mostrar_boas_vindas",
                "fronteira 02 — depois de limpar",
            )
            texto = (
                f"{n} arquivo(s) \u00b7 {Path(raiz).name}\n"
                f"Clique num arquivo abaixo para injetar no contexto."
            )
            _diag(
                "PainelChat.mostrar_boas_vindas",
                f"fronteira 03 — antes de adicionar | chars={len(texto)}",
            )
            self._scroll.add("sistema", texto)
            _diag(
                "PainelChat.mostrar_boas_vindas",
                "saída"
                f" | duração_ms={(time.perf_counter() - inicio) * 1000:.1f}",
            )
        except Exception as exc:
            log.excecao("ias.py", "PainelChat.mostrar_boas_vindas", str(exc))
            raise
        finally:
            _diag_watchdog_fim(watchdog)

    def mostrar_continuacao(self, n: int, raiz: str):
        self._scroll.limpar()
        self._scroll.add("sistema",
            f"Continuando ({n} msgs) \u00b7 {Path(raiz).name}")

    @Slot(str)
    def arquivo_salvo_no_disco(self, caminho_rel: str):
        """
        Chamado pelo PainelIA quando a IA gerou e salvou um arquivo.
        Mostra uma notificação bonita no chat com o caminho salvo.
        """
        self._scroll.add("salvo", caminho_rel)

    @Slot(str)
    def adicionar_hen(self, analise: str):
        """Adiciona análise hen? como bolha expander inline no chat, alinhada à direita."""
        bh = _BolhaHen(analise)
        bh.enviar_solicitado.connect(self.hen_enviar)

        # Mantém a mesma largura para qualquer veredicto e reserva espaço para
        # que o texto das sugestões possa quebrar linha sem alterar o layout.
        _vp_w = self._scroll.viewport().width()
        _w = max(260, min(360, _vp_w - 24)) if _vp_w > 0 else 320
        bh.setFixedWidth(_w)

        # Embrulha em QHBoxLayout pra alinhar à direita
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(8, 1, 8, 1)
        row.setSpacing(0)
        row.addStretch(1)
        row.addWidget(bh)   # sem stretch factor — largura controlada por setMaximumWidth

        self._scroll._lay.insertWidget(self._scroll._lay.count() - 1, container)
        self._scroll._fim()

    @Slot(str, str, str)
    def adicionar_agente(self, nome: str, verbo: str, texto: str):
        """Roteia info de agente para _BarraStatus ativa ou pill standalone."""
        self._scroll.adicionar_agente_barra(nome, verbo, texto)

    # ⚠️  função grande (53 linhas)
    def atualizar_tema(self, tema: dict):
        global _BG, _BG2, _SURF0, _SURF1, _OVER0, _TEXT, _BLUE, _GREEN, _RED, _GOLD
        _c = _cores()
        _BG    = _c["BG"]
        _BG2   = _c["BG2"]
        _SURF0 = _c["SURF0"]
        _SURF1 = _c["SURF1"]
        _OVER0 = _c["OVER0"]
        _TEXT  = _c["TEXT"]
        _BLUE  = _c["BLUE"]
        _GREEN = _c["GREEN"]
        _RED   = _c["RED"]
        _GOLD  = _c["GOLD"]

        ia  = tema.get("painel_ia", {})
        _if = tema.get("interface", {})
        fundo       = ia.get("fundo",             "#000000")
        fundo_inp   = _if.get("inputs",       ia.get("fundo_input", "#111111"))  # interface.inputs tem prioridade
        borda_foco  = ia.get("borda_input_foco",  "#4a90d9")
        texto       = ia.get("texto",             "#e0e0e0")
        texto_fraco = ia.get("texto_fraco",       "#888888")
        borda       = ia.get("borda",             "#1a1a1a")
        btn_fundo   = ia.get("botao_enviar_fundo","#4a90d9")
        btn_hover   = ia.get("botao_enviar_hover","#5ba0e9")
        btn_texto   = ia.get("botao_enviar_texto","#ffffff")

        self._scroll.setStyleSheet(f"""
            QScrollArea {{ background:{fundo}; border:1px solid {TODAS_BORDAS}; }}
            QScrollBar:vertical {{ background:{fundo_inp}; width:3px; border:1px solid {TODAS_BORDAS}; }}
            QScrollBar::handle:vertical {{ background:{borda}; border-radius:1px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
        """)
        self._scroll._cont.setStyleSheet(f"background:{fundo};")

        self.le.setStyleSheet(f"""
            QTextEdit {{
                background:{fundo_inp}; border:1px solid {TODAS_BORDAS};
                border-radius:8px; padding:5px 8px; color:{texto};
            }}
            QTextEdit:focus {{ border-color:{borda_foco}; }}
        """)

        self.btn_stop.setStyleSheet(self._stop_style())
        for chip in self.findChildren(_Chip):
            chip.atualizar_tema()
        for btn in self._cat_btns.values():
            btn.setStyleSheet(self._btn_perguntas_style())
        for menu in self._cat_menus.values():
            menu.setStyleSheet(self._menu_perguntas_style())

        # Frames internos — sem bordas separadoras visíveis
        from PySide6.QtWidgets import QFrame as _QF
        input_row = self.findChild(_QF, "input_row")
        if input_row:
            input_row.setStyleSheet(f"background:{_BG2}; border:1px solid {TODAS_BORDAS};")
        self._ctx_frame.setStyleSheet(f"background:{_BG2}; border:1px solid {TODAS_BORDAS};")
        self.btn_anexar.setStyleSheet(self._icon_style())
        self.btn_hen.setStyleSheet(self._icon_style())
        self.btn_hen.setIcon(icone_tema("mdi.robot-outline"))

    def atualizar_fonte(self, fonte: str, tamanho: int):
        self.le.setStyleSheet(
            self.le.styleSheet() +
            f" QTextEdit {{ font-family:'{fonte}'; font-size:{tamanho}pt; }}"
        )
