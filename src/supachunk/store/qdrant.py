"""Qdrant document store, colocated with the embeddings.

Instantiate with your existing ``qdrant_client.QdrantClient``; supachunk never
creates clients and takes no dependency on qdrant-client. Documents are not
vectors, so they live in a dedicated side collection in the same Qdrant
instance, one point per ``canonical_hash`` with the document in the payload
and a placeholder vector.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["QdrantDocStore"]


class QdrantDocStore:
    """Qdrant-backed :class:`supachunk.store.base.DocStoreProtocol` implementation."""

    def __init__(
        self,
        client: Any,
        *,
        collection: str = "supachunk_documents",
        ensure_collection: bool = True,
    ) -> None:
        raise NotImplementedError

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        raise NotImplementedError

    def get(self, doc_id: str) -> CanonicalDocument:
        raise NotImplementedError

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        raise NotImplementedError
