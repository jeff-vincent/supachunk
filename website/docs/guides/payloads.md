---
id: payloads
title: Payload mappings
sidebar_position: 5
---

# Payload mappings

`Chunk.to_payload()` produces a flat, JSON-safe dict; `Chunk.from_payload()` rebuilds
the chunk. The payload carries everything `stitch()` needs — span, pages, section path,
`canonical_hash` — so position and provenance arrive *with* the search hits and no
second query is needed.

```python
payload = chunk.to_payload()
# {
#   "chunk_id": "...",
#   "doc_id": "doc-1",
#   "canonical_hash": "...",
#   "span_start": 2480,
#   "span_end": 3194,
#   "embed_text": "...",
#   "display_text": "...",
#   "pages": [4, 5],
#   "page_labels": ["5", "6"],
#   "section_path": ["2. Pricing"],
#   "alignment_confidence": 1.0,
#   "payload_schema_version": 1,
#   ...your metadata
# }
```

Malformed payloads raise `PayloadError` on `from_payload` — missing fields never
produce half-built chunks.

## MongoDB Atlas Vector Search

Payloads are already MongoDB documents. Store the vector beside them:

```python
db.chunks.insert_many({**c.to_payload(), "embedding": v} for c, v in zip(chunks, vectors))
```

Exclude `embedding` and `_id` when projecting hits back, then `Chunk.from_payload(hit)`
directly. Use `chunk_id` as `_id` if you want idempotent upserts.

## Qdrant

The payload dict goes into the Qdrant point payload as-is; use `chunk_id` as the point
ID:

```python
client.upsert(
    collection_name="chunks",
    points=[
        models.PointStruct(id=c.chunk_id, vector=v, payload=c.to_payload())
        for c, v in zip(chunks, vectors)
    ],
)
```

Hits return the payload under `hit.payload` → `Chunk.from_payload(hit.payload)`.

## pgvector

One row per chunk; either dedicated columns or a single `jsonb` payload column:

```sql
CREATE TABLE chunks (
    chunk_id  TEXT PRIMARY KEY,
    embedding vector(1536),
    payload   JSONB NOT NULL
);
```

```python
cur.execute(
    "INSERT INTO chunks VALUES (%s, %s, %s) ON CONFLICT (chunk_id) DO NOTHING",
    (c.chunk_id, vector, json.dumps(c.to_payload())),
)
```

## Chroma

Chroma metadata is **scalar-only**: no lists or nested dicts. The documented mapping
flattens sequences (`pages` → `"4,5"`, `section_path` → `"2. Pricing"`) and
`from_payload` restores them. Use `display_text` as the Chroma document and
`embed_text` for the embedding you supply.

## General rules

- Treat the payload as **opaque**: write `to_payload()` output, read with
  `from_payload()`. Field names are stable within a `payload_schema_version`.
- Your `metadata` dict passes through untouched — put filterable fields there.
- Never mutate `span_*`, `canonical_hash` or `chunk_id` in storage; stitch-time
  verification will catch it, loudly.
