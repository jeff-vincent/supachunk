"""The two parallel pipelines under comparison.

Both flows share: the corpus, the semchunk chunker settings, the embedding
model, the MongoDB instance, the vector index settings, top-k and the context
token budget. They differ only in the layer supachunk provides.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import semchunk
from corpus import BenchDoc, BenchQuery

from supachunk import Chunk, MongoDocStore, Policy, build_canonical, stitch
from supachunk.adapters.semchunk import align_semchunk

CHUNK_WORDS = 18
VECTOR_INDEX = "vec"

Encoder = Callable[[Sequence[str]], list[list[float]]]


def make_chunker(words: int = CHUNK_WORDS) -> Any:
    return semchunk.chunkerify(lambda text: len(text.split()), chunk_size=words)


def approx_tokens(text: str) -> int:
    """The same heuristic supachunk's default policy uses."""
    return max(1, (len(text) + 3) // 4)


def ensure_vector_index(coll: Any, dimensions: int, timeout: float = 180.0) -> None:
    from pymongo.operations import SearchIndexModel

    existing = {idx["name"] for idx in coll.list_search_indexes()}
    if VECTOR_INDEX not in existing:
        coll.create_search_index(
            SearchIndexModel(
                name=VECTOR_INDEX,
                type="vectorSearch",
                definition={
                    "fields": [
                        {
                            "type": "vector",
                            "path": "embedding",
                            "numDimensions": dimensions,
                            "similarity": "cosine",
                        }
                    ]
                },
            )
        )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        info = next(iter(coll.list_search_indexes(VECTOR_INDEX)), None)
        if info is not None and info.get("queryable"):
            return
        time.sleep(1.0)
    raise TimeoutError(f"vector index on {coll.name} not queryable after {timeout}s")


def vector_search(coll: Any, query_vector: list[float], k: int) -> list[dict[str, Any]]:
    return list(
        coll.aggregate(
            [
                {
                    "$vectorSearch": {
                        "index": VECTOR_INDEX,
                        "path": "embedding",
                        "queryVector": query_vector,
                        "numCandidates": max(50, k * 20),
                        "limit": k,
                    }
                },
                {"$addFields": {"score": {"$meta": "vectorSearchScore"}}},
                {"$project": {"embedding": 0, "_id": 0}},
            ]
        )
    )


@dataclass
class IngestStats:
    seconds: float
    chunk_count: int


class BaselineFlow:
    """A typical pipeline without supachunk: raw text, bare string chunks,
    positional identity, score-ordered concatenation."""

    name = "baseline"

    def __init__(self, db: Any, *, chunk_words: int = CHUNK_WORDS, suffix: str = "") -> None:
        self.coll = db[f"bench_baseline_chunks{suffix}"]
        self.chunk_words = chunk_words

    def ingest(self, docs: Sequence[BenchDoc], encode: Encoder) -> IngestStats:
        chunker = make_chunker(self.chunk_words)
        started = time.monotonic()
        records: list[dict[str, Any]] = []
        for doc in docs:
            text = "\n".join(doc.raw_pages)
            for seq, chunk_text in enumerate(chunker(text)):
                records.append({"doc_id": doc.doc_id, "seq": seq, "text": chunk_text})
        vectors = encode([r["text"] for r in records])
        for record, vector in zip(records, vectors, strict=True):
            record["embedding"] = vector
        self.coll.insert_many(records)
        return IngestStats(time.monotonic() - started, len(records))

    def assemble(self, hits: list[dict[str, Any]], budget_tokens: int) -> str:
        parts: list[str] = []
        used = 0
        for hit in sorted(hits, key=lambda h: -h["score"]):
            cost = approx_tokens(hit["text"])
            if used + cost > budget_tokens:
                continue
            parts.append(hit["text"])
            used += cost
        return "\n\n".join(parts)

    def query(self, query_vector: list[float], k: int, budget_tokens: int) -> str:
        return self.assemble(vector_search(self.coll, query_vector, k), budget_tokens)


class SupachunkFlow:
    """The same pipeline with supachunk providing canonical text, cleaning,
    span alignment, stable IDs and stitch()."""

    name = "supachunk"

    def __init__(
        self, db: Any, *, gap: int = 400, chunk_words: int = CHUNK_WORDS, suffix: str = ""
    ) -> None:
        self.coll = db[f"bench_supachunk_chunks{suffix}"]
        self.store = MongoDocStore(db)
        self.gap = gap
        self.chunk_words = chunk_words

    def policy(self, budget_tokens: int) -> Policy:
        return Policy(gap=self.gap, budget_tokens=budget_tokens, snap="sentence")

    def ingest(self, docs: Sequence[BenchDoc], encode: Encoder) -> IngestStats:
        chunker = make_chunker(self.chunk_words)
        started = time.monotonic()
        payloads: list[dict[str, Any]] = []
        for doc in docs:
            canonical = build_canonical(doc.items)
            self.store.put(doc.doc_id, canonical)
            for chunk in align_semchunk(canonical, chunker, doc_id=doc.doc_id):
                payloads.append(chunk.to_payload())
        vectors = encode([p["embed_text"] for p in payloads])
        for payload, vector in zip(payloads, vectors, strict=True):
            payload["embedding"] = vector
        self.coll.insert_many(payloads)
        return IngestStats(time.monotonic() - started, len(payloads))

    def assemble(self, hits: list[dict[str, Any]], budget_tokens: int) -> str:
        scored = [(Chunk.from_payload(h), h["score"]) for h in hits]
        passages = stitch(scored, self.store, self.policy(budget_tokens))
        return "\n\n".join(p.render() for p in passages)

    def query(self, query_vector: list[float], k: int, budget_tokens: int) -> str:
        return self.assemble(vector_search(self.coll, query_vector, k), budget_tokens)


def contains_answer(context: str, query: BenchQuery) -> bool:
    return all(phrase in context for phrase in query.required_phrases)
