"""MongoDB document store, colocated with the embeddings.

Instantiate with your existing ``pymongo`` database (the same one whose
collections back Atlas Vector Search); supachunk never creates clients and
takes no dependency on pymongo. Canonical documents live in a dedicated
collection in the same database as the chunk embeddings, one document per
``canonical_hash`` — a natural fit, since MongoDB stores documents natively.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["MongoDocStore"]


class MongoDocStore:
    """MongoDB-backed :class:`supachunk.store.base.DocStoreProtocol` implementation.

    ``database`` is a ``pymongo.database.Database`` (or API-compatible object,
    e.g. from ``mongomock`` in tests). Documents are stored as::

        {
            "_id": canonical_hash,
            "doc_id": doc_id,        # unique index, created on first put
            "text": ...,
            "segments": [...],
            "boundaries": {...},
        }
    """

    def __init__(
        self,
        database: Any,
        *,
        collection: str = "supachunk_documents",
        ensure_indexes: bool = True,
    ) -> None:
        raise NotImplementedError

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        raise NotImplementedError

    def get(self, doc_id: str) -> CanonicalDocument:
        raise NotImplementedError

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        raise NotImplementedError
