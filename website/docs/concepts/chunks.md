---
id: chunks
title: Chunks
sidebar_position: 3
---

# Chunks

A supachunk `Chunk` is a typed record with stable identity and exact position — not a
bare string:

```python
from supachunk import Chunk

chunk.chunk_id  # deterministic, versioned ID
chunk.doc_id  # your key for the source document
chunk.canonical_hash  # which canonical text this was cut from
chunk.span  # exact position: [start, end)
chunk.embed_text  # what the embedder sees
chunk.display_text  # what goes into the LLM prompt
chunk.pages  # every PDF page index the span touches
chunk.page_labels  # printed labels, when known
chunk.section_path  # heading breadcrumb
chunk.alignment_confidence  # 1.0 for exact alignment, lower for fuzzy
chunk.flags  # lint flags (v0.2)
chunk.metadata  # your extra fields, passed through payloads
```

## `embed_text` vs `display_text`

What you embed usually differs from what you send the LLM. A common pattern embeds a
section breadcrumb with the chunk so retrieval understands context:

```text
embed_text:    "2. Pricing > Volume discounts\nDiscounts apply from 1M tokens..."
display_text:  "Discounts apply from 1M tokens..."
```

Most pipelines hand-roll this split with metadata hacks; supachunk makes it two typed
fields. Embed/LLM templating helpers land in v0.2 — see the
[roadmap](../roadmap.md).

Note that **the LLM prompt is assembled from canonical text, not `display_text`** — at
query time, `stitch()` slices stored canonical text by span, which is what allows
neighbouring text and gap bridging. `display_text` is the fallback rendering when a
passage is exactly one chunk.

## Payload round-trips

Chunks serialize to flat, JSON-safe dicts for vector-DB payloads and back:

```python
payload = chunk.to_payload()
chunk = Chunk.from_payload(payload)
```

The payload carries span, pages, section path and `canonical_hash` — everything
`stitch()` needs arrives with the search hits, so **query-time retrieval needs no
second vector query**. Mappings are documented for Qdrant, pgvector, Chroma and MongoDB
Atlas Vector Search in [Payload mappings](../guides/payloads.md).

## Stable identity

`chunk_id` is a hash over normalized chunk text, `canonical_hash` and an ID schema
version — nothing positional, nothing random. Re-ingesting an unchanged document
produces identical IDs; an unchanged paragraph keeps its ID even when chunk boundaries
elsewhere move. See [Chunk IDs](../guides/chunk-ids.md).
