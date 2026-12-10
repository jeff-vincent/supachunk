"""Qdrant document store, colocated with the embeddings.

Instantiate with your existing ``qdrant_client.QdrantClient``; supachunk
never creates clients. Documents are not vectors, so they live in two side
collections in the same Qdrant instance with placeholder one-dimensional
vectors:

- ``<collection>``: one point per document version. Qdrant point IDs must be
  UUIDs or integers, so the point ID is a UUID derived from the first 128
  bits of ``canonical_hash``; the full hash rides in the payload.
- ``<collection>_ids``: the ``doc_id -> canonical_hash`` mapping, one point
  per ``doc_id`` (UUID derived from the doc_id), repointed on re-ingest.

``qdrant_client`` types are imported lazily inside methods, so the module
itself keeps the zero-dependency guarantee.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from supachunk.canonical import CanonicalDocument, document_from_record, document_to_record
from supachunk.errors import DocumentNotFoundError

__all__ = ["QdrantDocStore"]

_PLACEHOLDER_VECTOR = [0.0]


def _hash_point_id(canonical_hash: str) -> str:
    try:
        return str(uuid.UUID(canonical_hash[:32]))
    except ValueError as exc:
        raise DocumentNotFoundError(f"no document with canonical_hash {canonical_hash!r}") from exc


def _doc_id_point_id(doc_id: str) -> str:
    digest = hashlib.sha256(f"supachunk-doc-id\x00{doc_id}".encode()).hexdigest()
    return str(uuid.UUID(digest[:32]))


class QdrantDocStore:
    """Qdrant-backed :class:`supachunk.store.base.DocStoreProtocol` implementation."""

    def __init__(
        self,
        client: Any,
        *,
        collection: str = "supachunk_documents",
        ensure_collection: bool = True,
    ) -> None:
        self._client = client
        self._docs = collection
        self._ids = f"{collection}_ids"
        if ensure_collection:
            self._ensure_collections()

    def _ensure_collections(self) -> None:
        from qdrant_client import models

        for name in (self._docs, self._ids):
            if not self._client.collection_exists(name):
                self._client.create_collection(
                    collection_name=name,
                    vectors_config=models.VectorParams(size=1, distance=models.Distance.DOT),
                )

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        from qdrant_client import models

        point_id = _hash_point_id(doc.canonical_hash)
        # Immutability: only write the document record if it is not present.
        existing = self._client.retrieve(self._docs, ids=[point_id], with_payload=False)
        if not existing:
            self._client.upsert(
                self._docs,
                points=[
                    models.PointStruct(
                        id=point_id,
                        vector=_PLACEHOLDER_VECTOR,
                        payload=document_to_record(doc),
                    )
                ],
            )
        self._client.upsert(
            self._ids,
            points=[
                models.PointStruct(
                    id=_doc_id_point_id(doc_id),
                    vector=_PLACEHOLDER_VECTOR,
                    payload={"doc_id": doc_id, "canonical_hash": doc.canonical_hash},
                )
            ],
        )

    def get(self, doc_id: str) -> CanonicalDocument:
        mapping = self._client.retrieve(
            self._ids, ids=[_doc_id_point_id(doc_id)], with_payload=True
        )
        if not mapping:
            raise DocumentNotFoundError(f"no document with doc_id {doc_id!r}")
        return self.get_by_hash(mapping[0].payload["canonical_hash"])

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        points = self._client.retrieve(
            self._docs, ids=[_hash_point_id(canonical_hash)], with_payload=True
        )
        if not points:
            raise DocumentNotFoundError(f"no document with canonical_hash {canonical_hash!r}")
        return document_from_record(dict(points[0].payload))
