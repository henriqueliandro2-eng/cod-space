# 📁 _PAINEL_DIREITO_/Ias/memoria/vetores/indice.py
"""
Índice FAISS — adicionar documentos, buscar por similaridade, persistir.

Persiste em: <raiz>/.hen/vetores/indice.faiss + metadados.json
Falha silenciosa se faiss-cpu não estiver instalado.

Instalação na venv da IDE (Windows):
    <venv_hen>\\Scripts\\pip install faiss-cpu

Dimensões: 384 (all-MiniLM-L6-v2).
Métrica: produto interno (IndexFlatIP) + vetores normalizados L2
         → equivalente a cosine similarity.
"""

from __future__ import annotations
import json
import time as _time
from pathlib import Path
from typing import Optional
from LOG_.log import log
from .embedder import Embedder
# Dimensão do modelo all-MiniLM-L6-v2
_DIM = 384

class IndiceVetorial:
    """
    Índice FAISS para busca semântica no projeto hen.

    Indexa:
      - Arquivos do projeto (chunks de 512 chars, stride 256)
      - Trechos de conversas passadas (persistidos no .hen/)

    Uso:
        indice = IndiceVetorial(raiz)
        indice.carregar_ou_criar()
        indice.adicionar_textos(["def foo():", "class Bar:"], fontes=["main.py", "main.py"])
        resultados = indice.buscar("como criar uma QThread", top_k=5)
        # [{"texto": ..., "fonte": ..., "score": ...}, ...]
        indice.salvar()
    """

    def __init__(self, raiz: Path):
        self._raiz = raiz
        self._pasta = raiz / ".hen" / "vetores"
        self._embedder = Embedder()
        self._indice = None        # faiss.IndexFlatIP — None se faiss ausente
        self._metadados: list[dict] = []  # [{"texto": str, "fonte": str}]
        self._timestamp: float = 0.0      # epoch em que o índice foi salvo por último

    # ── Ciclo de vida ─────────────────────────────────────────────────────────

    def carregar_ou_criar(self) -> bool:
        """
        Carrega índice do disco se existir; cria novo caso contrário.

        Retorna True se o índice está pronto para uso.
        Retorna False se faiss ou sentence-transformers não estiverem instalados.
        """
        if not self._embedder.disponivel():
            log.info("memoria/vetores/indice.py", "carregar_ou_criar",
                     "sentence-transformers não instalado — índice desativado")

            return False

        try:
            import faiss  # noqa: F401
        except ImportError:
            log.info("memoria/vetores/indice.py", "carregar_ou_criar",
                     "faiss-cpu não instalado — índice desativado")

            return False

        import faiss as _faiss
        self._pasta.mkdir(parents=True, exist_ok=True)
        caminho_idx  = self._pasta / "indice.faiss"
        caminho_meta = self._pasta / "metadados.json"

        caminho_ts = self._pasta / "timestamp.json"
        if caminho_idx.exists() and caminho_meta.exists():
            try:
                self._indice = _faiss.read_index(str(caminho_idx))
                with caminho_meta.open("r", encoding="utf-8") as f:
                    self._metadados = json.load(f)
                if caminho_ts.exists():
                    try:
                        self._timestamp = json.loads(
                            caminho_ts.read_text(encoding="utf-8")
                        ).get("criado_em", 0.0)
                    except Exception:
                        self._timestamp = 0.0
                log.ok("memoria/vetores/indice.py", "carregar_ou_criar",
                       f"Índice carregado: {self._indice.ntotal} vetores "
                       f"(ts={self._timestamp:.0f})")

                return True

            except Exception as exc:
                log.erro("memoria/vetores/indice.py", "carregar_ou_criar",
                         f"Erro ao carregar índice: {exc} — criando novo")

        # Cria novo índice vazio
        self._indice = _faiss.IndexFlatIP(_DIM)
        self._metadados = []
        log.ok("memoria/vetores/indice.py", "carregar_ou_criar",
               f"Novo índice FAISS criado (dim={_DIM})")

        return True

    # ── Operações ─────────────────────────────────────────────────────────────

    def adicionar_textos(self, textos: list[str], fontes: list[str]) -> None:
        """
        Gera embeddings e insere no índice.

        Args:
            textos: lista de strings a indexar
            fontes: nome do arquivo/origem de cada texto (mesmo comprimento)

        Textos curtos (< 10 chars) são ignorados.
        """
        if self._indice is None:
            log.info("memoria/vetores/indice.py", "adicionar_textos",
                     "Índice não inicializado — chame carregar_ou_criar() antes")

            return

        import numpy as _np
        validos = [
            (t, f) for t, f in zip(textos, fontes)
            if t and len(t.strip()) >= 10
        ]
        if not validos:

            return

        textos_v, fontes_v = zip(*validos)
        vetores = self._embedder.encode(list(textos_v))
        if vetores is None:
            log.erro("memoria/vetores/indice.py", "adicionar_textos",
                     "encode() falhou — embeddings não gerados")

            return

        arr = _np.array(vetores, dtype="float32")
        self._indice.add(arr)
        for t, f in zip(textos_v, fontes_v):
            self._metadados.append({"texto": t, "fonte": f})

        log.ok("memoria/vetores/indice.py", "adicionar_textos",
               f"{len(validos)} trechos indexados — total: {self._indice.ntotal}")

    def buscar(self, query: str, top_k: int = 5) -> list[dict]:
        """
        Retorna os top_k trechos mais similares à query.

        Retorna lista de dicts: {"texto": str, "fonte": str, "score": float}
        Retorna [] se índice vazio, faiss ausente ou erro.

        Args:
            query:  string de busca
            top_k:  número máximo de resultados
        """
        if self._indice is None or self._indice.ntotal == 0:

            return []

        import numpy as _np
        vetor_q = self._embedder.encode([query])
        if vetor_q is None or not vetor_q:

            return []

        arr_q = _np.array(vetor_q, dtype="float32")
        k = min(top_k, self._indice.ntotal)

        try:
            scores, indices = self._indice.search(arr_q, k)
        except Exception as exc:
            log.erro("memoria/vetores/indice.py", "buscar", str(exc))

            return []

        resultados = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self._metadados):
                continue
            meta = self._metadados[idx]
            resultados.append({
                "texto":  meta["texto"],
                "fonte":  meta["fonte"],
                "score":  float(score),
            })

        return resultados

    def salvar(self) -> None:
        """
        Persiste índice, metadados e timestamp em <raiz>/.hen/vetores/.

        Sem-op se índice não inicializado ou pasta não existir.
        """
        if self._indice is None:

            return

        import faiss as _faiss
        self._pasta.mkdir(parents=True, exist_ok=True)
        try:
            _faiss.write_index(self._indice, str(self._pasta / "indice.faiss"))
            with (self._pasta / "metadados.json").open("w", encoding="utf-8") as f:
                json.dump(self._metadados, f, ensure_ascii=False, indent=2)
            # Grava timestamp de criação do índice
            self._timestamp = _time.time()
            (self._pasta / "timestamp.json").write_text(
                json.dumps({"criado_em": self._timestamp}),
                encoding="utf-8",
            )
            log.ok("memoria/vetores/indice.py", "salvar",
                   f"Índice salvo: {self._indice.ntotal} vetores em {self._pasta}")
        except Exception as exc:
            log.erro("memoria/vetores/indice.py", "salvar", str(exc))

    # ── Suporte incremental ───────────────────────────────────────────────────

    def esta_atualizado(self, caminhos: list) -> bool:
        """
        Retorna True se nenhum arquivo .py foi modificado após o timestamp
        do índice. Usado por _FaissIndexWorker para skip quando tudo está atual.
        """
        if self._timestamp == 0.0:
            return False  # índice nunca foi persistido
        if self._indice is None or self._indice.ntotal == 0:
            return False
        for caminho in caminhos:
            if not str(caminho).endswith(".py"):
                continue
            try:
                if Path(caminho).stat().st_mtime > self._timestamp:
                    return False
            except Exception:
                return False
        return True

    def limpar(self) -> None:
        """Descarta todos os vetores e metadados para reconstrução do zero."""
        try:
            import faiss as _faiss
            self._indice = _faiss.IndexFlatIP(_DIM)
        except Exception:
            self._indice = None
        self._metadados  = []
        self._timestamp  = 0.0
