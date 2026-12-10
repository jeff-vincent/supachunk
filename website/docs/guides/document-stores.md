---
id: document-stores
title: Document stores
sidebar_position: 6
---

# Document stores

The document store holds, per `canonical_hash`: canonical text, the segment table and
the boundary index. At query time, `stitch()` makes **one key-value fetch per involved
document** — documents are immutable, so these fetches cache indefinitely.

## Colocation: pass your own database

The store is a three-method interface; where the bytes live is your choice. The primary
implementations **colocate documents with your chunks**: you pass the database client
you already use for the vector store at instantiation. supachunk never opens
connections, which is also how the core keeps zero dependencies.

```python
from supachunk.store import (
    MongoDocStore,  # collection beside your Atlas Vector Search collection
    PgvectorDocStore,  # table beside your embeddings table
    QdrantDocStore,  # side collection in the same Qdrant instance
    ChromaDocStore,  # side collection in the same Chroma instance
    DocStore,  # in-memory, dev/tests
    SQLiteDocStore,  # standalone fallback
)
```

### MongoDB

```python
db = MongoClient("mongodb+srv://...").get_database("rag")
store = MongoDocStore(db, collection="supachunk_documents")
```

One MongoDB document per canonical document version in `supachunk_documents`
(`_id = canonical_hash`, written with `$setOnInsert` only, so records are
immutable), plus a `supachunk_documents_ids` collection mapping
`doc_id → canonical_hash`. Re-ingesting a changed source repoints the mapping;
old versions stay reachable by hash, and several `doc_id`s can share one
identical document. The most natural fit of all the backends — storing a
document next to your vector collection is just what MongoDB does.

### pgvector (Postgres)

```python
store = PgvectorDocStore(conn)  # any DB-API 2.0 connection with %s placeholders
```

Creates (or expects) two tables mirroring the SQLite layout:
`supachunk_documents` (`canonical_hash` primary key, `record JSONB`, written
with `ON CONFLICT DO NOTHING` so records are immutable) and
`supachunk_documents_ids` (`doc_id` primary key, repointed on re-ingest).
Same database, same backups, and `put()` can share a transaction with your
embedding inserts.

### Qdrant

```python
store = QdrantDocStore(client, collection="supachunk_documents")
```

Documents aren't vectors, so they live in two dedicated side collections with
placeholder one-dimensional vectors: one point per document version (point ID
is a UUID derived from `canonical_hash`, since Qdrant IDs must be UUIDs or
integers; the full hash rides in the payload) plus a `doc_id → canonical_hash`
mapping collection repointed on re-ingest.

### Chroma

```python
store = ChromaDocStore(client, collection="supachunk_documents")
```

Two side collections: canonical text rides in Chroma's document field keyed by
`canonical_hash`, with the segment table and cleaning report serialized to JSON
strings (Chroma metadata is scalar-only), plus a `doc_id` mapping collection.
Placeholder embeddings are supplied explicitly so Chroma never runs a default
embedding function over canonical text.

### In-memory & SQLite

```python
store = DocStore()  # development and tests
store = SQLiteDocStore("documents.db")  # standalone persistence (stdlib sqlite3)
```

Use SQLite only when your vector database can't reasonably hold document blobs and you
still need persistence without another service.

Persistent stores (SQLite, MongoDB) serialize canonical text, the segment table and
the cleaning report; the boundary index is deterministic and rebuilt on load, so
stored records stay small and immune to index-format drift.

## Implementing your own

Satisfy `DocStoreProtocol` — three methods — and `stitch()` will use it:

```python
class MyDocStore:
    def put(self, doc_id: str, doc: CanonicalDocument) -> None: ...
    def get(self, doc_id: str) -> CanonicalDocument: ...
    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument: ...
```

Contract: documents are immutable (re-putting the same hash is a no-op), missing keys
raise `DocumentNotFoundError`, and lookups may be cached forever.

## The hash check

Every chunk payload carries the `canonical_hash` it was cut from. When `stitch()`
resolves a document and the hashes disagree — stale index, mutated store — it raises
`CanonicalHashMismatchError` rather than assembling context from the wrong text.
