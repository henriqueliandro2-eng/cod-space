# 📁 _PAINEL_DIREITO_/Ias/memoria/vetores/embedder.py
"""
Embedder local — gera vetores sem API key.

Usa sentence-transformers com modelo leve (all-MiniLM-L6-v2, 80 MB, 384 dims).
Roda na venv da IDE. Falha silenciosa se não instalado.

Instalação na venv da IDE (Windows):
    <venv_hen>\\Scripts\\pip install sentence-transformers faiss-cpu
"""

from __future__ import annotations
from typing import Optional
from LOG_.log import log
# Modelo leve — 80 MB, 384 dims, roda CPU sem GPU, sem API key
_MODELO_PADRAO = "all-MiniLM-L6-v2"

class Embedder:
    """
    Wrapper sobre sentence-transformers.SentenceTransformer.

    Instância única por processo — carregar o modelo é custoso (~2s).
    GrafoWorker mantém a referência viva para reutilização.

    Uso:
        emb = Embedder()
        vetores = emb.encode(["def foo():", "class Bar:"])
        # vetores: list de listas de float (384 dims cada) ou None se indisponível
    """

    def __init__(self, modelo: str = _MODELO_PADRAO):
        self._modelo_nome = modelo
        self._model = None  # carregado sob demanda (lazy)

    def disponivel(self) -> bool:
        """Retorna True se sentence-transformers estiver instalado."""
        try:
            import sentence_transformers  # noqa: F401

            return True

        except ImportError:

            return False

    def carregar(self) -> bool:
        """
        Carrega o modelo se ainda não carregado.
        Retorna True se bem-sucedido, False se biblioteca ausente.

        Na primeira chamada baixa o modelo (~80 MB) se não estiver em cache.
        Chamadas seguintes usam o cache local do Hugging Face.
        """
        if self._model is not None:

            return True

        if not self.disponivel():
            log.info("memoria/vetores/embedder.py", "carregar",
                     "sentence-transformers não instalado — embeddings desativados")

            return False

        try:
            from sentence_transformers import SentenceTransformer
            log.info("memoria/vetores/embedder.py", "carregar",
                     f"Carregando modelo '{self._modelo_nome}'...")
            self._model = SentenceTransformer(self._modelo_nome, device="cpu")
            log.ok("memoria/vetores/embedder.py", "carregar",
                   f"Modelo '{self._modelo_nome}' pronto")

            return True

        except Exception as exc:
            log.erro("memoria/vetores/embedder.py", "carregar", str(exc))

            return False

    def encode(self, textos: list[str]) -> Optional[list]:
        """
        Gera embeddings para uma lista de textos.

        Retorna lista de listas de float (384 dims por texto),
        normalizados L2 (prontos para produto interno como similaridade).
        Retorna None se sentence-transformers não disponível.

        Args:
            textos: lista de strings a codificar

        Returns:
            list[list[float]] com shape (len(textos), 384) ou None
        """
        if not textos:

            return []

        if self._model is None and not self.carregar():

            return None

        try:
            vetores = self._model.encode(
                textos,
                normalize_embeddings=True,   # normalização L2 — correto para produto interno
                show_progress_bar=False,
                batch_size=32,
            )

            return vetores.tolist()

        except Exception as exc:
            log.erro("memoria/vetores/embedder.py", "encode", str(exc))

            return None
