# 📁 _PAINEL_DIREITO_/Ias/ias_works.py

import json
from PySide6.QtCore import Signal, QObject
import requests
from LOG_.log import log
from COMPARTILHADO_.THREAD.diagnostico_workers import diagnostico_workers

class IAWorker(QObject):
    resposta_chunk = Signal(str)
    resposta_fim   = Signal(str)
    erro           = Signal(str)

    def __init__(self, mensagens: list, config: dict):
        super().__init__()
        self.mensagens  = mensagens
        self.config     = config
        self._cancelado = False   # IMP-15: flag de cancelamento
        self._resp      = None    # IMP-15: referência à resposta Ollama para fechar

    # IMP-15: cancelamento real — define flag e fecha conexão Ollama se ativa
    def cancelar(self):
        self._cancelado = True
        diagnostico_workers.cancel(self, reason="user_orchestrator")
        if self._resp is not None:
            try:
                self._resp.close()
            except Exception:
                pass

    def rodar(self):
        nome   = self.config.get("nome", "IA")
        tipo   = self.config.get("tipo", "?")
        modelo = self.config.get("modelo", "?")
        log.info("ias_works.py", "rodar",
                 f"[IAWorker] Iniciando '{nome}' | tipo={tipo} | modelo={modelo}")
        diagnostico_workers.run_enter(self, provider=nome, provider_type=tipo)
        try:
            if tipo == "interna":
                self._ollama()
            else:
                self._rede()
        except Exception as e:
            if self._cancelado:
                log.info("ias_works.py", "rodar",
                         f"[IAWorker] '{nome}' cancelado — exceção suprimida: {e}")
                return   # cancelado → não emite erro nem fim
            diagnostico_workers.error(self, e)
            log.erro("ias_works.py", "rodar", f"[IAWorker] ERRO em '{nome}': {e}")
            self.erro.emit(str(e))
        finally:
            diagnostico_workers.run_exit(self, cancelled=self._cancelado)

    def _rede(self):
        """Chama qualquer IA externa com API compatível com OpenAI (OpenRouter,
        ChatGPT, Groq, Mistral, etc.) — só muda base_url e chave."""
        from openai import OpenAI
        import re as _re
        base_url = (self.config.get("base_url") or "").strip().rstrip("/")
        # garante protocolo — sem https:// o httpx constrói URL errada (path duplicado)
        if base_url and not base_url.startswith("http"):
            base_url = "https://" + base_url
        # remove /chat/completions do final se o usuário colou a URL completa do endpoint
        base_url = _re.sub(r"/chat/completions$", "", base_url).rstrip("/")
        if not base_url:
            raise ValueError(
                f"URL não configurada para '{self.config.get('nome', 'IA')}'. "
                "Edite o provedor e preencha a URL da API."
            )
        chave = (
            self.config.get("chave")
            or self.config.get("chave_rede")
            or self.config.get("openrouter_key")
            or ""
        )
        modelo = self.config.get("modelo", "")
        chave_status = "configurada" if chave else "vazia"
        log.info("ias_works.py", "_rede",
                 f"URL={base_url} | modelo={modelo} | chave={chave_status}")
        client = OpenAI(base_url=base_url, api_key=chave)
        stream = client.chat.completions.create(
            model=modelo,
            messages=self.mensagens,
            max_tokens=self.config.get("max_tokens", 4096),
            temperature=0.7,
            stream=True,
        )
        full = ""
        chunks = 0
        diagnostico_workers.event(
            "STREAM_START",
            task=getattr(self, "_hen_diag_task", None),
            component=getattr(self, "_hen_diag_component", None),
            turn_id=getattr(self, "_hen_diag_turn_id", None),
            pipeline_stage=getattr(self, "_hen_diag_stage", None),
            provider=nome if "nome" in locals() else self.config.get("nome", "IA"),
        )
        for chunk in stream:
            if self._cancelado:          # IMP-15: aborta o loop ao cancelar
                log.info("ias_works.py", "_rede", "Cancelado no meio do stream")
                return
            delta = chunk.choices[0].delta.content or ""
            if delta:
                full += delta
                chunks += 1
                self.resposta_chunk.emit(delta)
        if self._cancelado:
            return
        log.ok("ias_works.py", "_rede", f"Resposta recebida ({len(full)} chars)")
        diagnostico_workers.result(
            self, result_kind="stream_complete", chunks=chunks, chars=len(full)
        )
        self.resposta_fim.emit(full)

    def _ollama(self):
        """Chama IA local via Ollama (protocolo próprio)."""
        base = (
            self.config.get("base_url")
            or self.config.get("ollama_url")
            or "http://localhost:11434"
        )
        url    = f"{base.rstrip('/')}/api/chat"
        modelo = self.config.get("modelo", "llama3")
        log.info("ias_works.py", "_ollama", f"POST {url} | modelo={modelo}")
        body = {
            "model":    modelo,
            "messages": self.mensagens,
            "stream":   True,
        }
        # IMP-15: guarda referência para cancelar() poder fechar a conexão
        self._resp = requests.post(url, json=body, stream=True, timeout=120)
        try:
            self._resp.raise_for_status()
            full = ""
            for line in self._resp.iter_lines():
                if self._cancelado:      # IMP-15: sai do loop ao cancelar
                    log.info("ias_works.py", "_ollama", "Cancelado no meio do stream")
                    return
                if not line:
                    continue
                data  = json.loads(line)
                delta = data.get("message", {}).get("content", "")
                if delta:
                    full += delta
                    self.resposta_chunk.emit(delta)
                if data.get("done"):
                    break
        finally:
            self._resp = None   # libera referência após uso
        if self._cancelado:
            return
        log.ok("ias_works.py", "_ollama", f"Resposta recebida ({len(full)} chars)")
        diagnostico_workers.result(
            self, result_kind="stream_complete", chunks=len(full), chars=len(full)
        )
        self.resposta_fim.emit(full)
