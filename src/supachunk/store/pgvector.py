"""pgvector (Postgres) document store, colocated with the embeddings.

Instantiate with your existing Postgres connection (psycopg, psycopg2 or a
DB-API compatible wrapper); supachunk never creates connections and takes no
dependency on a driver. Documents live in a ``supachunk_documents`` table in
the same database — and optionally the same transaction — as the chunk
embeddings table.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["PgvectorDocStore"]


class PgvectorDocStore:
    """Postgres-backed :class:`supachunk.store.base.DocStoreProtocol` implementation.

    ``connection`` is any DB-API 2.0 connection. ``create_table()`` (or
    ``ensure_schema=True``) creates::

        CREATE TABLE IF NOT EXISTS supachunk_documents (
            canonical_hash TEXT PRIMARY KEY,
            doc_id         TEXT UNIQUE,
            text           TEXT NOT NULL,
            segments       JSONB NOT NULL,
            boundaries     JSONB NOT NULL
        )
    """

    def __init__(
        self,
        connection: Any,
        *,
        table: str = "supachunk_documents",
        ensure_schema: bool = True,
    ) -> None:
        raise NotImplementedError

    def create_table(self) -> None:
        raise NotImplementedError

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        raise NotImplementedError

    def get(self, doc_id: str) -> CanonicalDocument:
        raise NotImplementedError

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        raise NotImplementedError
