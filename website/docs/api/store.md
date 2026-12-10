---
id: store
title: supachunk.store
sidebar_position: 8
---

# `supachunk.store`

Document storage keyed by `canonical_hash`. See
[Document stores](../guides/document-stores.md) for the colocation guide.

## `DocStoreProtocol`

```python
@runtime_checkable
class DocStoreProtocol(Protocol):
    def put(self, doc_id: str, doc: CanonicalDocument) -> None: ...
    def get(self, doc_id: str) -> CanonicalDocument: ...
    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument: ...
```

Contract: documents are immutable (re-putting the same `canonical_hash` is a no-op);
missing keys raise [`DocumentNotFoundError`](./errors.md); lookups may be cached
indefinitely.

## Colocated implementations

All take **your existing client** — supachunk never opens connections.

```python
MongoDocStore(database, *, collection="supachunk_documents", ensure_indexes=True)
# database: pymongo.database.Database (mongomock works in tests). Two collections:
# <collection> keyed by _id=canonical_hash (immutable records), and
# <collection>_ids mapping doc_id -> canonical_hash (repointed on re-ingest).

PgvectorDocStore(connection, *, table="supachunk_documents", ensure_schema=True)
# connection: any DB-API 2.0 connection using %s placeholders (psycopg/psycopg2).
# Two tables: <table> (canonical_hash PK, record JSONB, insert-only) and
# <table>_ids (doc_id PK). Also: create_tables().

QdrantDocStore(client, *, collection="supachunk_documents", ensure_collection=True)
# client: qdrant_client.QdrantClient (":memory:" local mode works in tests).
# Two side collections with 1-d placeholder vectors; point IDs are UUIDs
# derived from canonical_hash / doc_id.

ChromaDocStore(client, *, collection="supachunk_documents")
# client: chromadb client (EphemeralClient works in tests). Two side
# collections; segments/report serialized to JSON strings (scalar-only
# metadata); explicit placeholder embeddings bypass default embedding functions.
```

## Standalone implementations

```python
DocStore()
# In-memory; development and tests.

SQLiteDocStore(path)
# Stdlib sqlite3 file; fallback when the vector DB can't hold document blobs.
# Also: close().
```
