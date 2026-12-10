"""M6: the real-corpus benchmark — real documentation, natural questions,
verbatim gold evidence, and the serious baselines.

Run ``python benchmarks/download_real_corpus.py`` first (pinned FastAPI docs,
MIT license); these tests skip without it.

No win is asserted for any flow on the real corpus: the numbers are recorded.
The structural assertions are sanity only (gold evidence exists verbatim in
the corpus; contexts respect the budget).
"""

from __future__ import annotations

from typing import Any

import pytest
from flows import (
    BaselineFlow,
    NeighborExpansionFlow,
    SentenceWindowFlow,
    SupachunkFlow,
    approx_tokens,
    contains_answer,
    ensure_vector_index,
    vector_search,
)

from conftest import BUDGET_TOKENS, TOP_K, _encoder, record
from supachunk import build_canonical

pytestmark = pytest.mark.benchmark


@pytest.fixture(scope="module")
def real(db: Any, embedder: Any) -> dict[str, Any]:
    from real_corpus import load_real_corpus

    try:
        docs, queries = load_real_corpus()
    except FileNotFoundError as exc:
        pytest.skip(str(exc))

    # Sanity: every gold evidence phrase exists verbatim in its document's
    # canonical text (the pinned ref guarantees this; drift fails loudly).
    canonical_by_id = {doc.doc_id: build_canonical(doc.items) for doc in docs}
    for query in queries:
        for phrase in query.required_phrases:
            assert phrase in canonical_by_id[query.doc_id].text, (query.doc_id, phrase)

    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")

    baseline = BaselineFlow(db, suffix="_real")
    sentence_window = SentenceWindowFlow(db, suffix="_real")
    supa = SupachunkFlow(db, suffix="_real")
    neighbor = NeighborExpansionFlow(db, suffix="_real")
    baseline.ingest(docs, encode_docs)
    sentence_window.ingest(docs, encode_docs)
    supa.ingest(docs, encode_docs)
    neighbor.coll = baseline.coll

    dimensions = len(encode_docs(["probe"])[0])
    for flow in (baseline, sentence_window, supa):
        ensure_vector_index(flow.coll, dimensions)

    vectors = encode_query([q.text for q in queries])
    return {
        "flows": {f.name: f for f in (baseline, neighbor, sentence_window, supa)},
        "queries": queries,
        "query_vectors": {q.text: v for q, v in zip(queries, vectors, strict=True)},
    }


def test_real_corpus_containment(real: dict[str, Any]) -> None:
    queries = real["queries"]
    results = {}
    tokens = {}
    for name, flow in real["flows"].items():
        contained = 0
        used = 0
        for query in queries:
            hits = vector_search(flow.coll, real["query_vectors"][query.text], TOP_K)
            context = flow.assemble(hits, BUDGET_TOKENS)
            assert approx_tokens(context) <= BUDGET_TOKENS
            contained += contains_answer(context, query)
            used += approx_tokens(context)
        results[name] = contained / len(queries)
        tokens[name] = used / len(queries)
    record(
        "REAL corpus containment",
        "  ".join(f"{name} {rate:.0%}" for name, rate in results.items()),
    )
    record(
        "REAL corpus mean context tokens",
        "  ".join(f"{name} {t:.0f}" for name, t in tokens.items()),
    )
    # Recorded, not asserted: on a real corpus any of these flows may win.
    # The only requirement is that supachunk never assembles *nothing* when
    # others find the evidence.
    assert results["supachunk"] > 0


def test_real_corpus_labels_resolve_to_sections(real: dict[str, Any]) -> None:
    """Real markdown has no pages; labels must degrade gracefully and still
    carry the section breadcrumb."""
    flow = real["flows"]["supachunk"]
    query = real["queries"][0]
    hits = vector_search(flow.coll, real["query_vectors"][query.text], TOP_K)
    context = flow.assemble(hits, BUDGET_TOKENS)
    assert "§" in context
