# supachunk

Span-tracked RAG preprocessing. supachunk sits between a parser or splitter and a
vector store (ingest), and between the vector store and the LLM prompt (context
assembly). Every chunk gets a stable identity and an exact position in one canonical
text; position then drives stitching, labelling, stable IDs and lint — deterministically,
with no LLM calls and zero required dependencies.

> Status: pre-alpha scaffold. The API below is the target shape from the
> [product spec](./spec.md); most functions are not implemented yet.

## Install

```sh
pip install supachunk                 # core, zero dependencies
pip install "supachunk[semchunk]"     # with a splitter adapter extra
```

## Usage sketch

```python
from supachunk import build_canonical, align, stitch, DocStore, Policy, Chunk

store = DocStore()  # in-memory or SQLite
doc = build_canonical(items)  # items: parser output per page or item
store.put("doc-1", doc)

chunks = align(doc, splitter(doc.text), doc_id="doc-1")
payloads = [c.to_payload() for c in chunks]  # -> vector DB

# query time
hits = [Chunk.from_payload(p) for p in vector_search(query)]
policy = Policy(gap=200, budget_tokens=2000, label="[{doc} · p.{pages} · §{section}]")
passages = stitch(hits, store, policy)
context = "\n\n".join(p.render() for p in passages)
```

## Layout

- [`src/supachunk/canonical.py`](./src/supachunk/canonical.py) — canonical text builder, segment table
- [`src/supachunk/cleaning.py`](./src/supachunk/cleaning.py) — default cleaner, opt-in profiles, cleaning report
- [`src/supachunk/chunk.py`](./src/supachunk/chunk.py) — `Chunk` type and vector-DB payload helpers
- [`src/supachunk/ids.py`](./src/supachunk/ids.py) — deterministic, versioned chunk IDs
- [`src/supachunk/boundaries.py`](./src/supachunk/boundaries.py) — sentence/paragraph/heading boundary index
- [`src/supachunk/adapters/`](./src/supachunk/adapters) — span alignment for semchunk, Chonkie, LangChain
- [`src/supachunk/store/`](./src/supachunk/store) — document store (in-memory, SQLite)
- [`src/supachunk/stitch.py`](./src/supachunk/stitch.py) — query-time passage stitching, `Policy`, labels

## Development

```sh
pip install -e . --group dev
pytest
ruff check . && ruff format --check .
mypy
```

## License

[MIT](./LICENSE)
