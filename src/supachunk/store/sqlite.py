"""Standalone SQLite document store (fallback).

The preferred stores colocate documents with the chunks in your vector
database (see :mod:`supachunk.store.pgvector`, ``qdrant``, ``chroma``,
``mongodb``). Use this one when that database cannot hold document blobs and
you still need persistence. Uses only the standard library ``sqlite3`` module,
keeping the zero-dependency guarantee.
"""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

from supachunk.canonical import CanonicalDocument, document_from_record, document_to_record
from supachunk.errors import DocumentNotFoundError

if TYPE_CHECKING:
    from os import PathLike

__all__ = ["SQLiteDocStore"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS supachunk_documents (
    canonical_hash TEXT PRIMARY KEY,
    record         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS supachunk_doc_ids (
    doc_id         TEXT PRIMARY KEY,
    canonical_hash TEXT NOT NULL REFERENCES supachunk_documents(canonical_hash)
);
"""


class SQLiteDocStore:
    """SQLite :class:`supachunk.store.base.DocStoreProtocol` implementation.

    Stores canonical text, segment table and cleaning report keyed by
    ``canonical_hash``; rows are immutable once written. The boundary index is
    rebuilt deterministically on load.
    """

    def __init__(self, path: str | PathLike[str]) -> None:
        self._conn = sqlite3.connect(str(path))
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        record = json.dumps(document_to_record(doc))
        with self._conn:
            # Immutability: the first record for a hash wins.
            self._conn.execute(
                "INSERT OR IGNORE INTO supachunk_documents (canonical_hash, record) VALUES (?, ?)",
                (doc.canonical_hash, record),
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO supachunk_doc_ids (doc_id, canonical_hash) VALUES (?, ?)",
                (doc_id, doc.canonical_hash),
            )

    def get(self, doc_id: str) -> CanonicalDocument:
        row = self._conn.execute(
            "SELECT d.record FROM supachunk_documents d "
            "JOIN supachunk_doc_ids i ON i.canonical_hash = d.canonical_hash "
            "WHERE i.doc_id = ?",
            (doc_id,),
        ).fetchone()
        if row is None:
            raise DocumentNotFoundError(f"no document with doc_id {doc_id!r}")
        return document_from_record(json.loads(row[0]))

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        row = self._conn.execute(
            "SELECT record FROM supachunk_documents WHERE canonical_hash = ?",
            (canonical_hash,),
        ).fetchone()
        if row is None:
            raise DocumentNotFoundError(f"no document with canonical_hash {canonical_hash!r}")
        return document_from_record(json.loads(row[0]))

    def close(self) -> None:
        self._conn.close()
