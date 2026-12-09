# 📁 _PAINEL_DIREITO_/Ias/memoria/provedor.py
"""
Wrapper BaseChatModel sobre a lógica HTTP do IAWorker.

Porta EXATAMENTE a mesma lógica de ias_works.py — sem duplicar conceitos:
  _stream_rede()    → espelho de IAWorker._rede()   (OpenAI-compatible, SSE)
  _stream_ollama()  → espelho de IAWorker._ollama() (Ollama, ndjson)
  _generate_rede()  → mesma chamada, stream=False
  _generate_ollama()→ mesma chamada, stream=False

Adapta para a interface BaseChatModel do LangChain:
  _generate() → retorna ChatResult (não-streaming)
  _stream()   → itera ChatGenerationChunk (streaming)

ATENÇÃO: este módulo roda APENAS dentro de GrafoWorker (QThread).
         Nunca instanciar na thread principal.

Campo 'tipo':
  "rede"    → qualquer API OpenAI-compatible (OpenRouter, GPT, Groq, Mistral…)
  "interna" → Ollama local via protocolo próprio
"""

from __future__ import annotations
import json
import re
from typing import Any, Iterator, List, Optional
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.outputs import (
    ChatGeneration,
    ChatGenerationChunk,
    ChatResult,
)

from LOG_.log import log
# ── Helpers de conversão de mensagens ────────────────────────────────────────

def _msgs_para_dict(messages: List[BaseMessage]) -> list:
    """
    Converte lista de BaseMessage para lista de dicts OpenAI/Ollama.

    SystemMessage  → role "system"
    HumanMessage   → role "user"
    AIMessage      → role "assistant"
    qualquer outro → role "user"   (fallback seguro)
    """
    out = []
    for msg in messages:
        if isinstance(msg, SystemMessage):
            role = "system"
        elif isinstance(msg, HumanMessage):
            role = "user"
        elif isinstance(msg, AIMessage):
            role = "assistant"
        else:
            role = "user"
        out.append({"role": role, "content": str(msg.content)})

    return out

def _normalizar_url(url: str) -> str:
    """
    Normaliza a URL do provedor — espelho de IAWorker._rede().

    • Garante protocolo https:// se ausente.
    • Remove /chat/completions do final se o usuário colou o endpoint completo.
    """
    url = (url or "").strip().rstrip("/")
    if url and not url.startswith("http"):
        url = "https://" + url
    url = re.sub(r"/chat/completions$", "", url).rstrip("/")

    return url

# ── BaseChatModel ─────────────────────────────────────────────────────────────

class ProvedorHen(BaseChatModel):
    """
    Adapter entre provedor_para_papel() do hen e o LangChain.

    Campos — espelham o dict retornado por provedor_para_papel():
        url_base   : endpoint do provider (ex.: "https://openrouter.ai/api/v1")
        modelo     : nome do modelo      (ex.: "openai/gpt-4o-mini")
        api_key    : chave da API        (vazia para Ollama local)
        tipo       : "rede" | "interna"  (interna = Ollama)
        temperatura: 0.0 – 2.0
        max_tokens : limite de tokens na resposta
        timeout    : timeout HTTP em segundos
    """

    url_base: str
    modelo: str
    api_key: str = ""
    tipo: str = "rede"
    temperatura: float = 0.7
    max_tokens: int = 4096
    timeout: int = 120

    @property
    def _llm_type(self) -> str:
        return "provedor_hen"

    # ── Interface LangChain pública ───────────────────────────────────────────

    def _generate( self, messages: List[BaseMessage], stop: Optional[List[str]] = None, run_manager: Optional[CallbackManagerForLLMRun] = None, **kwargs: Any, ) -> ChatResult:
        """
        Chamada síncrona não-streaming.

        Usada pelos nós planejador, critico e hen_no — que não emitem
        chunks em tempo real (resposta completa de uma vez).
        """
        msgs = _msgs_para_dict(messages)
        chave_resumo = (
            (self.api_key[:4] + "…" + self.api_key[-4:])
            if len(self.api_key) > 10
            else ("(vazia)" if not self.api_key else self.api_key)
        )
        log.info(
            "memoria/provedor.py", "_generate",
            f"tipo={self.tipo} | url={self.url_base} | modelo={self.modelo} | chave={chave_resumo}",
        )

        if self.tipo == "interna":
            texto = self._generate_ollama(msgs)
        else:
            texto = self._generate_rede(msgs)

        log.ok("memoria/provedor.py", "_generate",
               f"Resposta recebida ({len(texto)} chars)")

        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=texto))])

    # ⚠️  sem return explícito
    def _stream( self, messages: List[BaseMessage], stop: Optional[List[str]] = None, run_manager: Optional[CallbackManagerForLLMRun] = None, **kwargs: Any, ) -> Iterator[ChatGenerationChunk]:
        """
        Chamada streaming — usada pelo nó respondedor.

        Cada chunk emitido aqui chega ao GrafoWorker via callback do LangChain,
        que por sua vez emite o Signal chunk_emitido para a UI.

        Espelho direto de IAWorker._rede() / IAWorker._ollama(), adaptado
        para yield de ChatGenerationChunk em vez de Signal.emit().
        """
        msgs = _msgs_para_dict(messages)
        log.info(
            "memoria/provedor.py", "_stream",
            f"tipo={self.tipo} | url={self.url_base} | modelo={self.modelo}",
        )

        streamed_chars = 0
        erro_stream: Exception | None = None
        try:
            fonte = (
                self._stream_ollama(msgs, run_manager)
                if self.tipo == "interna"
                else self._stream_rede(msgs, run_manager)
            )
            for chunk in fonte:
                conteudo = chunk.content or ""
                if conteudo:
                    streamed_chars += len(str(conteudo))
                yield chunk
        except Exception as exc:
            erro_stream = exc

        if streamed_chars > 0 and erro_stream is not None:
            raise erro_stream
        if streamed_chars > 0:
            return

        motivo = (
            f" ({erro_stream})"
            if erro_stream is not None
            else " (stream encerrou sem conteúdo)"
        )
        log.aviso(
            "memoria/provedor.py",
            "_stream",
            f"Streaming vazio; usando chamada síncrona no mesmo provedor{motivo}",
        )
        resultado = self._generate(
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        )
        texto = resultado.generations[0].message.content or ""
        if not texto:
            raise RuntimeError(
                "A IA não retornou conteúdo nem no streaming nem na chamada síncrona. "
                "Selecione um modelo específico nas configurações da IA "
                "(em vez de openrouter/free)."
            )
        if run_manager:
            run_manager.on_llm_new_token(str(texto))
        yield ChatGenerationChunk(message=AIMessageChunk(content=str(texto)))

    # ── Implementações OpenAI-compatible (rede) ───────────────────────────────

    def _generate_rede(self, msgs: list) -> str:
        """
        Espelho de IAWorker._rede() com stream=False.
        Retorna o texto completo da resposta.
        """
        from openai import OpenAI
        url = _normalizar_url(self.url_base)
        if not url:

            raise ValueError(

                f"URL não configurada para o provedor. "
                "Edite o provedor e preencha a URL da API."
            )

        client = OpenAI(base_url=url, api_key=self.api_key or "sem-chave")
        resposta = client.chat.completions.create(
            model=self.modelo,
            messages=msgs,
            max_tokens=self.max_tokens,
            temperature=self.temperatura,
            stream=False,
        )

        return resposta.choices[0].message.content or ""

    # ⚠️  sem return explícito
    def _stream_rede( self, msgs: list, run_manager: Optional[CallbackManagerForLLMRun], ) -> Iterator[ChatGenerationChunk]:
        """
        Espelho de IAWorker._rede() com stream=True.

        Itera o SSE do provider OpenAI-compatible e:
          1. chama run_manager.on_llm_new_token(delta) → callback do LangChain
          2. yield ChatGenerationChunk → acumulado pelo LangGraph
        """
        from openai import OpenAI
        url = _normalizar_url(self.url_base)
        if not url:

            raise ValueError(

                "URL não configurada para o provedor. "
                "Edite o provedor e preencha a URL da API."
            )

        client = OpenAI(base_url=url, api_key=self.api_key or "sem-chave")
        stream = client.chat.completions.create(
            model=self.modelo,
            messages=msgs,
            max_tokens=self.max_tokens,
            temperature=self.temperatura,
            stream=True,
        )

        full = ""
        for chunk in stream:
            delta = chunk.choices[0].delta.content or ""
            if not delta:
                continue
            full += delta
            if run_manager:
                run_manager.on_llm_new_token(delta)

            yield ChatGenerationChunk(message=AIMessageChunk(content=delta))

        log.ok("memoria/provedor.py", "_stream_rede",
               f"Stream concluído ({len(full)} chars)")

    # ── Implementações Ollama (interna) ───────────────────────────────────────

    def _generate_ollama(self, msgs: list) -> str:
        """
        Espelho de IAWorker._ollama() com stream=False.
        Retorna o texto completo da resposta.
        """
        import requests as _req
        base = _normalizar_url(self.url_base) or "http://localhost:11434"
        url = f"{base}/api/chat"
        body = {
            "model":    self.modelo,
            "messages": msgs,
            "stream":   False,
        }
        log.info("memoria/provedor.py", "_generate_ollama",
                 f"POST {url} | modelo={self.modelo}")
        r = _req.post(url, json=body, timeout=self.timeout)
        r.raise_for_status()

        return r.json().get("message", {}).get("content", "")

    # ⚠️  sem return explícito
    def _stream_ollama( self, msgs: list, run_manager: Optional[CallbackManagerForLLMRun], ) -> Iterator[ChatGenerationChunk]:
        """
        Espelho de IAWorker._ollama() com stream=True.

        Itera ndjson linha a linha e:
          1. chama run_manager.on_llm_new_token(delta)
          2. yield ChatGenerationChunk
          3. para quando "done": true
        """
        import requests as _req
        base = _normalizar_url(self.url_base) or "http://localhost:11434"
        url = f"{base}/api/chat"
        body = {
            "model":    self.modelo,
            "messages": msgs,
            "stream":   True,
        }
        log.info("memoria/provedor.py", "_stream_ollama",
                 f"POST {url} | modelo={self.modelo}")

        full = ""
        with _req.post(url, json=body, stream=True, timeout=self.timeout) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                data = json.loads(line)
                delta = data.get("message", {}).get("content", "")
                if delta:
                    full += delta
                    if run_manager:
                        run_manager.on_llm_new_token(delta)

                    yield ChatGenerationChunk(message=AIMessageChunk(content=delta))

                if data.get("done"):
                    break

        log.ok("memoria/provedor.py", "_stream_ollama",
               f"Stream Ollama concluído ({len(full)} chars)")

    # ── Fábrica ───────────────────────────────────────────────────────────────

    @classmethod
    def de_provedor_hen(cls, cfg: dict) -> "ProvedorHen":
        """
        Cria instância a partir do dict retornado por provedor_para_papel().

        Campos esperados (ias_Config.carregar_provedores()):
            base_url, modelo, tipo, chave | chave_rede,
            [temperatura, max_tokens, timeout]
        """
        url = _normalizar_url(cfg.get("base_url") or "")

        return cls(

            url_base=url,
            modelo=cfg.get("modelo", ""),
            api_key=(
                cfg.get("chave")
                or cfg.get("chave_rede")
                or cfg.get("openrouter_key")
                or ""
            ),
            tipo=cfg.get("tipo", "rede"),
            temperatura=cfg.get("temperatura", 0.7),
            max_tokens=cfg.get("max_tokens", 4096),
            timeout=cfg.get("timeout", 120),
        )
