"""The two parallel pipelines under comparison.

Both flows share: the corpus, the semchunk chunker settings, the embedding
model, the MongoDB instance, the vector index settings, top-k and the context
token budget. They differ only in the layer supachunk provides.
"""

from __future__ import annotations

import re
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
            cost = approx_tokens(hit["text"]) + 2  # separator reserve, as in stitch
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
    """Folded containment (see scoring.fold): parsers disagree about
    ligatures, Unicode forms and line-break hyphenation, and raw-text
    newlines wrap evidence — none of which is a quality difference."""
    from scoring import fold

    folded = fold(context)
    return all(fold(p) in folded for p in query.required_phrases)


class CleanedBaselineFlow(BaselineFlow):
    """Control: supachunk's cleaner, nothing else. Canonical text is chunked
    naively and joined score-first — isolating stitching from cleaning."""

    name = "cleaned-baseline"

    def __init__(self, db: Any, *, chunk_words: int = CHUNK_WORDS, suffix: str = "") -> None:
        super().__init__(db, chunk_words=chunk_words, suffix=suffix)
        self.coll = db[f"bench_cleaned_chunks{suffix}"]

    def ingest(self, docs: Sequence[BenchDoc], encode: Encoder) -> IngestStats:
        chunker = make_chunker(self.chunk_words)
        started = time.monotonic()
        records: list[dict[str, Any]] = []
        for doc in docs:
            canonical = build_canonical(doc.items)  # same cleaner as supachunk
            for seq, chunk_text in enumerate(chunker(canonical.text)):
                records.append({"doc_id": doc.doc_id, "seq": seq, "text": chunk_text})
        vectors = encode([r["text"] for r in records])
        for record, vector in zip(records, vectors, strict=True):
            record["embedding"] = vector
        self.coll.insert_many(records)
        return IngestStats(time.monotonic() - started, len(records))


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge overlapping/adjacent inclusive [lo, hi] intervals."""
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


class NeighborExpansionFlow(BaselineFlow):
    """Small-to-big stand-in: naive chunks, each hit expanded with its stored
    +/-1 sequence neighbours at query time (parent-document style).

    Fair assembly (M6.1): overlapping expansions are interval-merged per
    document before budgeting — merging overlaps is exactly what stitch()
    does, so a baseline without it would be weaker than a competent
    implementation.
    """

    name = "neighbor"

    def __init__(self, db: Any, *, chunk_words: int = CHUNK_WORDS, suffix: str = "") -> None:
        super().__init__(db, chunk_words=chunk_words, suffix=suffix)
        self.coll = db[f"bench_neighbor_chunks{suffix}"]

    def assemble(self, hits: list[dict[str, Any]], budget_tokens: int) -> str:
        per_doc: dict[str, list[tuple[int, int]]] = {}
        for hit in hits:
            per_doc.setdefault(hit["doc_id"], []).append((max(0, hit["seq"] - 1), hit["seq"] + 1))
        groups: list[tuple[float, str]] = []
        for doc_id, intervals in per_doc.items():
            for lo, hi in merge_intervals(intervals):
                score = max(
                    h["score"] for h in hits if h["doc_id"] == doc_id and lo <= h["seq"] <= hi
                )
                rows = list(
                    self.coll.find(
                        {"doc_id": doc_id, "seq": {"$gte": lo, "$lte": hi}}, {"embedding": 0}
                    ).sort("seq", 1)
                )
                groups.append((score, "\n".join(r["text"] for r in rows)))
        parts: list[str] = []
        used = 0
        for _, text in sorted(groups, key=lambda g: -g[0]):
            cost = approx_tokens(text) + 2  # separator reserve, as in stitch
            if used + cost > budget_tokens:
                continue
            parts.append(text)
            used += cost
        return "\n\n".join(parts)


class SentenceWindowFlow:
    """Sentence-window retriever stand-in: one embedding per sentence, each
    replaced by its +/-2-sentence window at query time.

    Fair assembly (M6.1): overlapping windows from adjacent hits are
    interval-merged per document before budgeting, so budget is never spent
    on repeated text.
    """

    name = "sentence-window"
    window = 2

    _SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\u201c\"'(\[])")

    def __init__(self, db: Any, *, suffix: str = "") -> None:
        self.coll = db[f"bench_sentence_window{suffix}"]

    def _sentences(self, text: str) -> list[str]:
        flat = " ".join(text.split())
        return [s for s in self._SENTENCE_BREAK.split(flat) if s]

    def ingest(self, docs: Sequence[BenchDoc], encode: Encoder) -> IngestStats:
        started = time.monotonic()
        records: list[dict[str, Any]] = []
        for doc in docs:
            sentences = self._sentences("\n".join(doc.raw_pages))
            for i, sentence in enumerate(sentences):
                records.append({"doc_id": doc.doc_id, "seq": i, "text": sentence})
        vectors = encode([r["text"] for r in records])
        for record, vector in zip(records, vectors, strict=True):
            record["embedding"] = vector
        self.coll.insert_many(records)
        return IngestStats(time.monotonic() - started, len(records))

    def assemble(self, hits: list[dict[str, Any]], budget_tokens: int) -> str:
        """Greedy sentence-level dedupe: hits (score order) contribute their
        window's *not-yet-included* sentences, each charged once. Avoids both
        failure modes: duplicated text (naive windows) and giant merged
        groups that get budget-skipped whole (naive interval merging)."""
        included: dict[str, set[int]] = {}
        used = 0
        text_cache: dict[tuple[str, int], str] = {}
        order: list[tuple[float, str]] = []  # (score, doc_id) first-inclusion order
        for hit in sorted(hits, key=lambda h: -h["score"]):
            doc_id = hit["doc_id"]
            lo, hi = max(0, hit["seq"] - self.window), hit["seq"] + self.window
            rows = list(
                self.coll.find(
                    {"doc_id": doc_id, "seq": {"$gte": lo, "$lte": hi}}, {"embedding": 0}
                ).sort("seq", 1)
            )
            new_rows = [r for r in rows if r["seq"] not in included.get(doc_id, set())]
            if not new_rows:
                continue
            cost = approx_tokens(" ".join(r["text"] for r in new_rows)) + 2
            if used + cost > budget_tokens:
                continue
            if doc_id not in included:
                order.append((hit["score"], doc_id))
            included.setdefault(doc_id, set()).update(r["seq"] for r in new_rows)
            for r in rows:
                text_cache[(doc_id, r["seq"])] = r["text"]
            used += cost
        parts: list[str] = []
        for _, doc_id in order:
            for lo, hi in merge_intervals([(s, s) for s in included[doc_id]]):
                parts.append(
                    " ".join(
                        text_cache[(doc_id, s)]
                        for s in range(lo, hi + 1)
                        if (doc_id, s) in text_cache
                    )
                )
        return "\n\n".join(parts)

    def query(self, query_vector: list[float], k: int, budget_tokens: int) -> str:
        return self.assemble(vector_search(self.coll, query_vector, k), budget_tokens)


class SupachunkSentenceFlow(SupachunkFlow):
    """supachunk at sentence granularity: one chunk per canonical-text
    sentence (exact spans by construction), then stitch(). Separates
    retrieval-granularity effects from assembly effects when compared with
    the sentence-window flow."""

    name = "supachunk-sent"

    def __init__(self, db: Any, *, gap: int = 400, suffix: str = "") -> None:
        super().__init__(db, gap=gap, suffix=suffix)
        self.coll = db[f"bench_supachunk_sent{suffix}"]

    def ingest(self, docs: Sequence[BenchDoc], encode: Encoder) -> IngestStats:
        from collections import Counter

        from supachunk import Span
        from supachunk.adapters.base import chunk_from_span

        started = time.monotonic()
        payloads: list[dict[str, Any]] = []
        for doc in docs:
            canonical = build_canonical(doc.items)
            self.store.put(doc.doc_id, canonical)
            index = canonical.boundary_index
            assert index is not None
            occurrences: Counter[str] = Counter()
            for start, end in zip(index.sentence_starts, index.sentence_ends, strict=True):
                chunk = chunk_from_span(
                    canonical, doc_id=doc.doc_id, span=Span(start, end), occurrences=occurrences
                )
                payloads.append(chunk.to_payload())
        vectors = encode([p["embed_text"] for p in payloads])
        for payload, vector in zip(payloads, vectors, strict=True):
            payload["embedding"] = vector
        self.coll.insert_many(payloads)
        return IngestStats(time.monotonic() - started, len(payloads))


class SupachunkExpandFlow(SupachunkFlow):
    """supachunk with Policy(expand_to_budget=True): same index as the main
    supachunk flow (share its collection and store), unused budget spent on
    paragraph-wise expansion."""

    name = "supachunk+expand"

    def policy(self, budget_tokens: int) -> Policy:
        return Policy(
            gap=self.gap, budget_tokens=budget_tokens, snap="sentence", expand_to_budget=True
        )
