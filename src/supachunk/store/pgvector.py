"""pgvector (Postgres) document store, colocated with the embeddings.

Instantiate with your existing Postgres connection (psycopg, psycopg2 or any
DB-API 2.0 driver using ``%s`` placeholders); supachunk never creates
connections and takes no dependency on a driver. Documents live in two tables
in the same database — and, because the caller owns the connection, ``put``
can share a transaction with embedding inserts.
"""

from __future__ import annotations

import json
from typing import Any

from supachunk.canonical import CanonicalDocument, document_from_record, document_to_record
from supachunk.errors import DocumentNotFoundError

__all__ = ["PgvectorDocStore"]


class PgvectorDocStore:
    """Postgres-backed :class:`supachunk.store.base.DocStoreProtocol` implementation.

    ``connection`` is any DB-API 2.0 connection. ``create_tables()`` (or
    ``ensure_schema=True``) creates::

        CREATE TABLE IF NOT EXISTS <table> (
            canonical_hash TEXT PRIMARY KEY,
            record         JSONB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS <table>_ids (
            doc_id         TEXT PRIMARY KEY,
            canonical_hash TEXT NOT NULL REFERENCES <table>(canonical_hash)
        );

    Document records are immutable (``ON CONFLICT DO NOTHING``); re-ingesting
    a changed source repoints the ``doc_id`` mapping. The boundary index is
    rebuilt deterministically on load.
    """

    def __init__(
        self,
        connection: Any,
        *,
        table: str = "supachunk_documents",
        ensure_schema: bool = True,
    ) -> None:
        if not table.replace("_", "").isalnum():
            raise ValueError(f"invalid table name: {table!r}")
        self._conn = connection
        self._table = table
        if ensure_schema:
            self.create_tables()

    def create_tables(self) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"CREATE TABLE IF NOT EXISTS {self._table} ("
                f"canonical_hash TEXT PRIMARY KEY, record JSONB NOT NULL)"
            )
            cur.execute(
                f"CREATE TABLE IF NOT EXISTS {self._table}_ids ("
                f"doc_id TEXT PRIMARY KEY, "
                f"canonical_hash TEXT NOT NULL REFERENCES {self._table}(canonical_hash))"
            )
        self._conn.commit()

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        record = json.dumps(document_to_record(doc))
        with self._conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {self._table} (canonical_hash, record) VALUES (%s, %s) "
                f"ON CONFLICT (canonical_hash) DO NOTHING",
                (doc.canonical_hash, record),
            )
            cur.execute(
                f"INSERT INTO {self._table}_ids (doc_id, canonical_hash) VALUES (%s, %s) "
                f"ON CONFLICT (doc_id) DO UPDATE SET canonical_hash = EXCLUDED.canonical_hash",
                (doc_id, doc.canonical_hash),
            )
        self._conn.commit()

    def get(self, doc_id: str) -> CanonicalDocument:
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT d.record FROM {self._table} d "
                f"JOIN {self._table}_ids i ON i.canonical_hash = d.canonical_hash "
                f"WHERE i.doc_id = %s",
                (doc_id,),
            )
            row = cur.fetchone()
        if row is None:
            raise DocumentNotFoundError(f"no document with doc_id {doc_id!r}")
        return self._load(row[0])

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT record FROM {self._table} WHERE canonical_hash = %s",
                (canonical_hash,),
            )
            row = cur.fetchone()
        if row is None:
            raise DocumentNotFoundError(f"no document with canonical_hash {canonical_hash!r}")
        return self._load(row[0])

    @staticmethod
    def _load(record: Any) -> CanonicalDocument:
        # JSONB columns come back as dicts from psycopg, as strings elsewhere.
        if isinstance(record, str):
            record = json.loads(record)
        return document_from_record(record)
