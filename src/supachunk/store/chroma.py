"""Chroma document store, colocated with the embeddings.

Instantiate with your existing ``chromadb`` client; supachunk never creates
clients and takes no dependency on chromadb. Documents live in a dedicated
side collection in the same Chroma instance, keyed by ``canonical_hash``,
using Chroma's document field for canonical text. Segment table and boundary
index are serialized to strings because Chroma metadata is scalar-only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["ChromaDocStore"]


class ChromaDocStore:
    """Chroma-backed :class:`supachunk.store.base.DocStoreProtocol` implementation."""

    def __init__(
        self,
        client: Any,
        *,
        collection: str = "supachunk_documents",
    ) -> None:
        raise NotImplementedError

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        raise NotImplementedError

    def get(self, doc_id: str) -> CanonicalDocument:
        raise NotImplementedError

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        raise NotImplementedError
