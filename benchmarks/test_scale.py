"""Stitch latency at corpus scale (spec section 10, scaled to CI-friendly size).

Stitching touches only the documents involved in a query's hits, so the
latency drivers are hits-per-query, document size and store resolve time —
not raw corpus size. This module builds a 1,000-document corpus, fires
scattered multi-document hit sets through stitch() against the in-memory and
SQLite stores, and stresses one pathological 300-page document.

Needs neither Docker nor the embedding model.
"""

from __future__ import annotations

import random
import time
from pathlib import Path
from statistics import quantiles

import pytest
from corpus import build_corpus
from flows import make_chunker
from recording import record

from supachunk import (
    Chunk,
    DocStore,
    ItemType,
    ParserItem,
    Policy,
    SQLiteDocStore,
    build_canonical,
)
from supachunk.adapters.semchunk import align_semchunk
from supachunk.stitch import stitch
from supachunk.store.base import DocStoreProtocol

pytestmark = pytest.mark.benchmark

NUM_DOCS = 1000
NUM_QUERIES = 200
DOCS_PER_QUERY = 3
HITS_PER_DOC = 3


@pytest.fixture(scope="module")
def big_corpus() -> tuple[list, dict[str, list[Chunk]]]:
    base_docs, _ = build_corpus(num_docs=10)
    chunker = make_chunker()
    docs = []
    chunks_by_doc: dict[str, list[Chunk]] = {}
    for i in range(NUM_DOCS):
        template = base_docs[i % len(base_docs)]
        doc_id = f"scale-{i}"
        items = [
            ParserItem(
                item.text.replace(template.product, f"{template.product} series {i}"),
                item_type=item.item_type,
                page_index=item.page_index,
                page_label=item.page_label,
                section_path=item.section_path,
            )
            for item in template.items
        ]
        canonical = build_canonical(items)
        docs.append((doc_id, canonical))
        chunks_by_doc[doc_id] = list(align_semchunk(canonical, chunker, doc_id=doc_id))
    return docs, chunks_by_doc


def _scattered_hit_sets(
    chunks_by_doc: dict[str, list[Chunk]], seed: int = 11
) -> list[list[tuple[Chunk, float]]]:
    rng = random.Random(seed)
    doc_ids = list(chunks_by_doc)
    hit_sets = []
    for _ in range(NUM_QUERIES):
        hits: list[tuple[Chunk, float]] = []
        for doc_id in rng.sample(doc_ids, DOCS_PER_QUERY):
            chunks = chunks_by_doc[doc_id]
            for chunk in rng.sample(chunks, min(HITS_PER_DOC, len(chunks))):
                hits.append((chunk, rng.random()))
        hit_sets.append(hits)
    return hit_sets


def _measure(store: DocStoreProtocol, hit_sets: list[list[tuple[Chunk, float]]]) -> list[float]:
    policy = Policy(budget_tokens=4000)
    times = []
    for hits in hit_sets:
        started = time.perf_counter()
        stitch(hits, store, policy)
        times.append(time.perf_counter() - started)
    return times


@pytest.mark.parametrize("store_kind", ["memory", "sqlite"])
def test_stitch_latency_at_1k_docs(
    big_corpus: tuple[list, dict[str, list[Chunk]]],
    store_kind: str,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    docs, chunks_by_doc = big_corpus
    store: DocStoreProtocol
    if store_kind == "memory":
        store = DocStore()
    else:
        path: Path = tmp_path_factory.mktemp("scale") / "docs.db"
        store = SQLiteDocStore(path)
    put_started = time.perf_counter()
    for doc_id, canonical in docs:
        store.put(doc_id, canonical)
    put_seconds = time.perf_counter() - put_started

    times = _measure(store, _scattered_hit_sets(chunks_by_doc))
    p50, p95 = quantiles(times, n=20)[9], quantiles(times, n=20)[18]
    record(
        f"stitch @1k docs ({store_kind})",
        f"p50 {p50 * 1000:.2f}ms  p95 {p95 * 1000:.2f}ms  "
        f"({NUM_QUERIES} queries x {DOCS_PER_QUERY} docs; store load {put_seconds:.1f}s)",
    )
    budget = 0.025 if store_kind == "memory" else 0.100
    assert p95 < budget, f"{store_kind} stitch p95 {p95 * 1000:.1f}ms over budget"


def test_stitch_on_a_pathological_document() -> None:
    """One 300-page document, 60 scattered hits, generous bridging."""
    rng = random.Random(3)
    items = []
    for page in range(300):
        items.append(
            ParserItem(
                f"{page + 1}. Section heading for page {page + 1}",
                item_type=ItemType.HEADING,
                page_index=page,
                section_path=(f"{page + 1}. Section heading for page {page + 1}",),
            )
        )
        for paragraph in range(4):
            words = " ".join(f"word{rng.randrange(500)}" for _ in range(30))
            items.append(
                ParserItem(
                    f"Paragraph {paragraph} of page {page}: {words}.",
                    page_index=page,
                    section_path=(f"{page + 1}. Section heading for page {page + 1}",),
                )
            )
    canonical = build_canonical(items)
    chunks = list(align_semchunk(canonical, make_chunker(), doc_id="monster"))
    store = DocStore()
    store.put("monster", canonical)

    hits = [(chunk, rng.random()) for chunk in rng.sample(chunks, 60)]
    policy = Policy(gap=600, budget_tokens=8000)
    started = time.perf_counter()
    passages = stitch(hits, store, policy)
    elapsed = time.perf_counter() - started
    record(
        "stitch on 300-page doc (60 hits)",
        f"{elapsed * 1000:.1f}ms -> {len(passages)} passages "
        f"({len(canonical.text) / 1000:.0f}k chars, {len(chunks)} chunks)",
    )
    assert elapsed < 0.25, f"pathological stitch took {elapsed * 1000:.0f}ms"
