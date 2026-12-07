# 📁 COMPARTILHADO_/atualizador.py
from PySide6.QtCore import QThread, Signal, QTimer
from COMPARTILHADO_.THREAD.thread_segura import _ThreadSegura
import requests
from CONFIGURA_ import VERSAO_APP
from COMPARTILHADO_.versionamento import (
    comparar_versoes,
    normalizar_versao,
    obter_versao_aplicativo,
)
from LOG_.log import log

_REPO_API = "https://api.github.com/repos/Henriq-Ls/hen-IDE/releases"
_REPO_URL = "https://github.com/Henriq-Ls/hen-IDE/releases/latest"


class _WorkerVerifica(_ThreadSegura):
    # (versao_remota, url_html, url_exe, body)
    nova_versao = Signal(str, str, str, str)

    def run(self):
        try:
            r = requests.get(_REPO_API, timeout=8)
            if r.status_code != 200:
                log.aviso("atualizador.py", "run", f"API retornou {r.status_code}")
                return

            lista = r.json()
            if not lista:
                log.aviso("atualizador.py", "run", "Nenhuma release encontrada")
                return

            releases = []
            for release in lista:
                if not isinstance(release, dict) or release.get("draft"):
                    continue
                if release.get("prerelease"):
                    continue
                versao = normalizar_versao(release.get("tag_name", ""))
                if versao:
                    releases.append((versao, release))
            if not releases:
                log.aviso(
                    "atualizador.py",
                    "run",
                    "Nenhuma release estável com SemVer válido foi encontrada",
                )
                return

            versao_normalizada, dados = releases[0]
            for candidata, release in releases[1:]:
                if comparar_versoes(candidata, versao_normalizada) > 0:
                    versao_normalizada, dados = candidata, release
            versao_remota = versao_normalizada[1:]
            url_html    = dados.get("html_url", _REPO_URL)
            body        = dados.get("body", "") or ""
            versao_local = normalizar_versao(obter_versao_aplicativo())
            if not versao_local:
                versao_local = normalizar_versao(VERSAO_APP)
            if not versao_local:
                log.aviso(
                    "atualizador.py",
                    "run",
                    f"Versão local inválida em VERSION: {VERSAO_APP!r}",
                )
                return

            # URL direta do .exe nos assets do release
            url_exe = ""
            for asset in dados.get("assets", []):
                if asset.get("name", "").endswith(".exe"):
                    url_exe = asset.get("browser_download_url", "")
                    break

            if comparar_versoes(versao_normalizada, versao_local) > 0:
                log.info("atualizador.py", "run", f"Nova versão disponível: {versao_remota}")
                self.nova_versao.emit(versao_remota, url_html, url_exe, body)
            else:
                log.ok("atualizador.py", "run", "hen IDE está atualizada")

        except Exception as e:
            log.aviso("atualizador.py", "run", f"Falha ao verificar atualização: {e}")


def verificar_atualizacao(barra_aba_topo, parent=None):
    worker = _WorkerVerifica(parent)
    worker.nova_versao.connect(barra_aba_topo.notificar_update)
    worker.finished.connect(worker.deleteLater)
    if parent is not None:
        timer = QTimer(parent)
        timer.setObjectName("UpdateCheckTimer")
        timer.setSingleShot(True)
        timer.timeout.connect(worker.start)
        timer.start(5000)
        parent._worker_atualizacao = worker
        parent._timer_atualizacao = timer
    else:
        QTimer.singleShot(5000, worker.start)
