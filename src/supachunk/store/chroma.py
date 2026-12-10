"""Chroma document store, colocated with the embeddings.

Instantiate with your existing ``chromadb`` client; supachunk never creates
clients. Documents live in two side collections in the same Chroma instance:

- ``<collection>``: one entry per document version, ``id = canonical_hash``,
  canonical text in Chroma's document field. Chroma metadata is scalar-only,
  so the segment table and cleaning report are serialized to JSON strings.
- ``<collection>_ids``: the ``doc_id -> canonical_hash`` mapping,
  ``id = doc_id``, repointed on re-ingest.

Placeholder one-dimensional embeddings are supplied explicitly so Chroma
never invokes a default embedding function on canonical text.
"""

from __future__ import annotations

import json
from typing import Any

from supachunk.canonical import CanonicalDocument, document_from_record, document_to_record
from supachunk.errors import DocumentNotFoundError

__all__ = ["ChromaDocStore"]

_PLACEHOLDER_EMBEDDING = [0.0]


class ChromaDocStore:
    """Chroma-backed :class:`supachunk.store.base.DocStoreProtocol` implementation."""

    def __init__(
        self,
        client: Any,
        *,
        collection: str = "supachunk_documents",
    ) -> None:
        self._docs = client.get_or_create_collection(collection, embedding_function=None)
        self._ids = client.get_or_create_collection(f"{collection}_ids", embedding_function=None)

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        record = document_to_record(doc)
        existing = self._docs.get(ids=[doc.canonical_hash])
        if not existing["ids"]:  # immutability: first record for a hash wins
            self._docs.upsert(
                ids=[doc.canonical_hash],
                documents=[doc.text],
                embeddings=[_PLACEHOLDER_EMBEDDING],
                metadatas=[
                    {
                        "segments": json.dumps(record["segments"]),
                        "removals_by_rule": json.dumps(record["removals_by_rule"]),
                    }
                ],
            )
        self._ids.upsert(
            ids=[doc_id],
            documents=[""],
            embeddings=[_PLACEHOLDER_EMBEDDING],
            metadatas=[{"canonical_hash": doc.canonical_hash}],
        )

    def get(self, doc_id: str) -> CanonicalDocument:
        mapping = self._ids.get(ids=[doc_id])
        if not mapping["ids"]:
            raise DocumentNotFoundError(f"no document with doc_id {doc_id!r}")
        return self.get_by_hash(mapping["metadatas"][0]["canonical_hash"])

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        found = self._docs.get(ids=[canonical_hash], include=["documents", "metadatas"])
        if not found["ids"]:
            raise DocumentNotFoundError(f"no document with canonical_hash {canonical_hash!r}")
        metadata = found["metadatas"][0]
        return document_from_record(
            {
                "canonical_hash": canonical_hash,
                "text": found["documents"][0],
                "segments": json.loads(metadata["segments"]),
                "removals_by_rule": json.loads(metadata["removals_by_rule"]),
            }
        )
