"""MongoDB document store, colocated with the embeddings.

Instantiate with your existing ``pymongo`` database (the same one whose
collections back Atlas Vector Search); supachunk never creates clients and
takes no dependency on pymongo. Canonical documents live in a dedicated
collection in the same database as the chunk embeddings, one document per
``canonical_hash`` — a natural fit, since MongoDB stores documents natively.
"""

from __future__ import annotations

from typing import Any

from supachunk.canonical import CanonicalDocument, document_from_record, document_to_record
from supachunk.errors import DocumentNotFoundError

__all__ = ["MongoDocStore"]


class MongoDocStore:
    """MongoDB-backed :class:`supachunk.store.base.DocStoreProtocol` implementation.

    ``database`` is a ``pymongo.database.Database`` (or API-compatible object,
    e.g. from ``mongomock`` in tests). Two collections are used:

    - ``<collection>``: one record per document version, keyed by
      ``_id = canonical_hash``. Immutable: fields are written on insert only.
    - ``<collection>_ids``: the ``doc_id -> canonical_hash`` mapping, keyed by
      ``_id = doc_id``. Re-ingesting a changed source repoints the mapping;
      multiple doc_ids may point at one document.

    The boundary index is rebuilt deterministically on load.
    """

    def __init__(
        self,
        database: Any,
        *,
        collection: str = "supachunk_documents",
        ensure_indexes: bool = True,
    ) -> None:
        self._docs = database[collection]
        self._ids = database[f"{collection}_ids"]
        if ensure_indexes:
            self._ids.create_index("canonical_hash")

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        record = document_to_record(doc)
        record.pop("canonical_hash")
        # Immutability: document fields are only ever written on insert.
        self._docs.update_one(
            {"_id": doc.canonical_hash},
            {"$setOnInsert": record},
            upsert=True,
        )
        self._ids.replace_one(
            {"_id": doc_id},
            {"_id": doc_id, "canonical_hash": doc.canonical_hash},
            upsert=True,
        )

    def get(self, doc_id: str) -> CanonicalDocument:
        mapping = self._ids.find_one({"_id": doc_id})
        if mapping is None:
            raise DocumentNotFoundError(f"no document with doc_id {doc_id!r}")
        return self.get_by_hash(mapping["canonical_hash"])

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        found = self._docs.find_one({"_id": canonical_hash})
        if found is None:
            raise DocumentNotFoundError(f"no document with canonical_hash {canonical_hash!r}")
        record = dict(found)
        record["canonical_hash"] = record.pop("_id")
        return document_from_record(record)
