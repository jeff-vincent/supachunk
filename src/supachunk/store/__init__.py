"""Document store: canonical text, segment table and boundary index by hash.

The store is a three-method interface (:class:`DocStoreProtocol`); where the
bytes live is the caller's choice. The primary implementations **colocate
documents with the chunks**: you pass the database client you already use for
the vector store at instantiation, and canonical documents land in the same
database (spec section 7). Because clients are passed in, supachunk never
creates connections and keeps its zero-dependency guarantee.

- :class:`PgvectorDocStore` — a table next to your embeddings table in Postgres.
- :class:`MongoDocStore` — a collection next to your Atlas Vector Search
  collection in the same MongoDB database.
- :class:`QdrantDocStore` — a side collection in the same Qdrant instance.
- :class:`ChromaDocStore` — a side collection in the same Chroma instance.
- :class:`DocStore` — in-memory, for development and tests.
- :class:`SQLiteDocStore` — standalone fallback when the vector database
  cannot hold document blobs.
"""

from __future__ import annotations

from supachunk.store.base import DocStoreProtocol
from supachunk.store.chroma import ChromaDocStore
from supachunk.store.memory import DocStore
from supachunk.store.mongodb import MongoDocStore
from supachunk.store.pgvector import PgvectorDocStore
from supachunk.store.qdrant import QdrantDocStore
from supachunk.store.sqlite import SQLiteDocStore

__all__ = [
    "ChromaDocStore",
    "DocStore",
    "DocStoreProtocol",
    "MongoDocStore",
    "PgvectorDocStore",
    "QdrantDocStore",
    "SQLiteDocStore",
]
