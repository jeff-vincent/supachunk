---
id: quickstart
title: Quickstart
sidebar_position: 3
---

# Quickstart

An end-to-end flow: parser items → canonical text → chunking → alignment → MongoDB
Atlas Vector Search → `$vectorSearch` → stitched, labelled context.

```bash
pip install "supachunk[semchunk]" pymongo openai   # extras used by this example
```

## 1. Ingest parser output

Your parser (Docling, PyMuPDF, MarkItDown-style tools) emits per-page or per-item text
with page, section and item-type metadata:

```python
from supachunk import ItemType, ParserItem

items = [
    ParserItem(
        "2. Pricing", item_type=ItemType.HEADING, page_index=4, section_path=("2. Pricing",)
    ),
    ParserItem(
        "Our pricing is usage-based. Enterprise plans include volume discounts.",
        page_index=4,
        page_label="5",
        section_path=("2. Pricing",),
    ),
    ParserItem(
        "Discounts apply from 1M tokens per month.",
        page_index=5,
        page_label="6",
        section_path=("2. Pricing",),
    ),
]
```

Note that items carry both the **PDF page index** and the **printed page label** — real
documents frequently disagree about what page "5" means.

## 2. Build canonical text and store it next to your vectors

```python
from pymongo import MongoClient

from supachunk import build_canonical
from supachunk.store import MongoDocStore

db = MongoClient("mongodb+srv://...").get_database("rag")
store = MongoDocStore(db)  # colocated with your Atlas Vector Search collection

doc = build_canonical(items)
store.put("doc-1", doc)
```

`build_canonical` cleans each item (conservatively, see [Cleaning](./guides/cleaning.md)),
concatenates with fixed separators, and records the
[segment table](./concepts/spans-and-segments.md). The result is immutable and keyed by
`canonical_hash`.

## 3. Chunk with any splitter, align to spans

```python
import semchunk

from supachunk import align

chunker = semchunk.chunkerify("gpt-4", chunk_size=256)
chunks = align(doc, chunker(doc.text), doc_id="doc-1")
```

`align` maps each chunk string back to an exact span in canonical text, resolves its
pages and section path from the segment table, and computes a
[deterministic chunk ID](./guides/chunk-ids.md).

## 4. Embed and insert

```python
from openai import OpenAI

oai = OpenAI()


def embed(texts: list[str]) -> list[list[float]]:
    res = oai.embeddings.create(model="text-embedding-3-small", input=texts)
    return [e.embedding for e in res.data]


vectors = embed([c.embed_text for c in chunks])
db.chunks.insert_many({**c.to_payload(), "embedding": v} for c, v in zip(chunks, vectors))
```

Note `c.embed_text`, not `c.display_text` — the two are
[deliberately separate](./concepts/chunks.md#embed_text-vs-display_text).

## 5. Query, then stitch into labelled context

```python
from supachunk import Chunk, Policy, stitch

query = "What volume discounts are available?"
hits = db.chunks.aggregate(
    [
        {
            "$vectorSearch": {
                "index": "chunks_vector_index",
                "path": "embedding",
                "queryVector": embed([query])[0],
                "numCandidates": 100,
                "limit": 8,
            }
        },
        {"$addFields": {"score": {"$meta": "vectorSearchScore"}}},
        {"$project": {"embedding": 0, "_id": 0}},
    ]
)
scored = [(Chunk.from_payload(h), h["score"]) for h in hits]

policy = Policy(gap=200, budget_tokens=2000, label="[{doc} · p.{pages} · §{section}]")
passages = stitch(scored, store, policy)
context = "\n\n".join(p.render() for p in passages)
# -> "[doc-1 · p.5–6 · §2. Pricing]\nOur pricing is usage-based. ..."
```

One vector query, one key-value document fetch, zero LLM calls. Neighbouring text comes
from slicing stored canonical text, so the LLM never sees text that cleaning removed.

## Where to next

- [Core concepts](./concepts/canonical-text.md) — the data model underneath this flow
- [Stitching](./guides/stitching.md) — gap bridging, boundary snapping, budgets, labels
- [Document stores](./guides/document-stores.md) — pgvector, Qdrant, Chroma and more
