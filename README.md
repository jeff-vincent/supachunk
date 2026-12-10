# supachunk

**[Documentation](https://jeff-vincent.github.io/supachunk/)**

Span-tracked RAG preprocessing. supachunk sits between a parser or splitter and a
vector store (ingest), and between the vector store and the LLM prompt (context
assembly). Every chunk gets a stable identity and an exact position in one canonical
text; position then drives stitching, labelling, stable IDs and lint — deterministically,
with no LLM calls and zero required dependencies.

> Status: core v0.1 implemented (canonical builder, cleaning, alignment, IDs,
> memory/SQLite/MongoDB stores, semchunk adapter, `stitch()`). Chonkie and
> LangChain adapters and the pgvector/Qdrant/Chroma stores are still stubs —
> see the [spec](./spec.md) and roadmap.

## Install

```sh
pip install supachunk                 # core, zero dependencies
pip install "supachunk[semchunk]"     # with a splitter adapter extra
```

## Usage

End-to-end flow: parser items → canonical text → chunking → alignment → MongoDB
Atlas Vector Search → `$vectorSearch` → stitched, labelled context.

```sh
pip install "supachunk[semchunk]" pymongo openai   # extras used by this example
```

```python
import semchunk
from openai import OpenAI
from pymongo import MongoClient

from supachunk import Chunk, ItemType, ParserItem, Policy, align, build_canonical, stitch
from supachunk.store import MongoDocStore

# 1. Ingest: per-page / per-item text from your parser (Docling, PyMuPDF, ...)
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

# 2. Build canonical text + segment table; store it next to your vectors
db = MongoClient("mongodb+srv://...").get_database("rag")
store = MongoDocStore(db)  # colocated with your Atlas Vector Search collection
doc = build_canonical(items)
store.put("doc-1", doc)

# 3. Chunk with any splitter, then align each chunk to a span in canonical text
chunker = semchunk.chunkerify("gpt-4", chunk_size=256)
chunks = align(doc, chunker(doc.text), doc_id="doc-1")

# 4. Embed chunk embed_text and insert payloads into the vector collection
oai = OpenAI()


def embed(texts: list[str]) -> list[list[float]]:
    res = oai.embeddings.create(model="text-embedding-3-small", input=texts)
    return [e.embedding for e in res.data]


vectors = embed([c.embed_text for c in chunks])
db.chunks.insert_many({**c.to_payload(), "embedding": v} for c, v in zip(chunks, vectors))

# 5. Query time: one $vectorSearch, then stitch hits into labelled context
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

Neighbouring text comes from slicing stored canonical text, so there is no second
vector query, and the LLM never sees text that cleaning removed.

Other stores: `PgvectorDocStore(conn)`, `QdrantDocStore(client)`, `ChromaDocStore(client)`,
`DocStore()` (in-memory, dev/tests) and `SQLiteDocStore(path)` (standalone fallback).

## Layout

- [`src/supachunk/canonical.py`](./src/supachunk/canonical.py) — canonical text builder, segment table
- [`src/supachunk/cleaning.py`](./src/supachunk/cleaning.py) — default cleaner, opt-in profiles, cleaning report
- [`src/supachunk/chunk.py`](./src/supachunk/chunk.py) — `Chunk` type and vector-DB payload helpers
- [`src/supachunk/ids.py`](./src/supachunk/ids.py) — deterministic, versioned chunk IDs
- [`src/supachunk/boundaries.py`](./src/supachunk/boundaries.py) — sentence/paragraph/heading boundary index
- [`src/supachunk/adapters/`](./src/supachunk/adapters) — span alignment for semchunk, Chonkie, LangChain
- [`src/supachunk/store/`](./src/supachunk/store) — document store, colocated with your vector DB (pgvector, MongoDB Atlas, Qdrant, Chroma); in-memory for dev, SQLite standalone fallback
- [`src/supachunk/stitch.py`](./src/supachunk/stitch.py) — query-time passage stitching, `Policy`, labels
- [`website/`](./website) — Docusaurus documentation site, deployed to GitHub Pages

## Development

```sh
pip install -e . --group dev
pytest
ruff check . && ruff format --check .
mypy
```

## License

[MIT](./LICENSE)
