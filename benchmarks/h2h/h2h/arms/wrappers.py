"""Framework wrappers around the shared ``CachedEmbedder`` (parity item 1).

Competitor arms must embed through the same cache so identical text gets
identical vectors in every arm; these adapters expose it as a LlamaIndex
``BaseEmbedding`` and a LangChain ``Embeddings``.
"""

from __future__ import annotations

from typing import Any

from h2h.types import Embedder


def llama_index_embedding(embedder: Embedder) -> Any:
    """The shared embedder as a LlamaIndex ``BaseEmbedding``."""
    from llama_index.core.embeddings import BaseEmbedding

    class SharedCacheEmbedding(BaseEmbedding):
        def _get_query_embedding(self, query: str) -> list[float]:
            return embedder.encode_query(query)

        def _get_text_embedding(self, text: str) -> list[float]:
            return embedder.encode_passages([text])[0]

        def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
            return embedder.encode_passages(texts)

        async def _aget_query_embedding(self, query: str) -> list[float]:
            return self._get_query_embedding(query)

        async def _aget_text_embedding(self, text: str) -> list[float]:
            return self._get_text_embedding(text)

    return SharedCacheEmbedding(model_name=embedder.model_id)


def langchain_embedding(embedder: Embedder) -> Any:
    """The shared embedder as a LangChain ``Embeddings``."""
    from langchain_core.embeddings import Embeddings

    class SharedCacheEmbeddings(Embeddings):
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return embedder.encode_passages(texts)

        def embed_query(self, text: str) -> list[float]:
            return embedder.encode_query(text)

    return SharedCacheEmbeddings()
