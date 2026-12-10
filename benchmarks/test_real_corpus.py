"""M6: the real-corpus benchmark — real documentation, natural questions,
verbatim gold evidence, and the serious baselines.

Run ``python benchmarks/download_real_corpus.py`` first (pinned FastAPI docs,
MIT license); these tests skip without it.

No win is asserted for any flow on the real corpus: the numbers are
recorded, with n stated and misses split into retrieval misses (no retrieved
unit contained the evidence) vs assembly misses (a retrieved unit had it,
the final context lost it).
"""

from __future__ import annotations

from typing import Any

import pytest
from flows import (
    BaselineFlow,
    NeighborExpansionFlow,
    SentenceWindowFlow,
    SupachunkExpandFlow,
    SupachunkFlow,
    SupachunkSentenceFlow,
    approx_tokens,
    contains_answer,
    ensure_vector_index,
    vector_search,
)

from conftest import BUDGET_TOKENS, TOP_K, _encoder, record
from supachunk import build_canonical

pytestmark = pytest.mark.benchmark

# The stored field holding each flow's *retrieval unit* text, used to
# attribute misses to retrieval vs assembly.
RETRIEVAL_UNIT_FIELD = {
    "baseline": "text",
    "neighbor": "text",
    "sentence-window": "text",
    "supachunk": "display_text",
    "supachunk-sent": "display_text",
    "supachunk+expand": "display_text",
}


@pytest.fixture(scope="module")
def real(db: Any, embedder: Any) -> dict[str, Any]:
    from real_corpus import load_real_corpus

    try:
        docs, queries = load_real_corpus()
    except FileNotFoundError as exc:
        pytest.skip(str(exc))

    canonical_by_id = {doc.doc_id: build_canonical(doc.items) for doc in docs}
    for query in queries:
        for phrase in query.required_phrases:
            assert phrase in canonical_by_id[query.doc_id].text, (query.doc_id, phrase)

    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")

    baseline = BaselineFlow(db, suffix="_real")
    sentence_window = SentenceWindowFlow(db, suffix="_real")
    supa = SupachunkFlow(db, suffix="_real")
    supa_sent = SupachunkSentenceFlow(db, suffix="_real")
    neighbor = NeighborExpansionFlow(db, suffix="_real")
    supa_expand = SupachunkExpandFlow(db, suffix="_real")
    baseline.ingest(docs, encode_docs)
    sentence_window.ingest(docs, encode_docs)
    supa.ingest(docs, encode_docs)
    supa_sent.ingest(docs, encode_docs)
    neighbor.coll = baseline.coll
    supa_expand.coll = supa.coll
    supa_expand.store = supa.store

    dimensions = len(encode_docs(["probe"])[0])
    for flow in (baseline, sentence_window, supa, supa_sent):
        ensure_vector_index(flow.coll, dimensions)

    vectors = encode_query([q.text for q in queries])
    flows = {f.name: f for f in (baseline, neighbor, sentence_window, supa, supa_sent, supa_expand)}
    return {
        "flows": flows,
        "queries": queries,
        "query_vectors": {q.text: v for q, v in zip(queries, vectors, strict=True)},
    }


def test_real_corpus_containment(real: dict[str, Any]) -> None:
    queries = real["queries"]
    results: dict[str, float] = {}
    tokens: dict[str, float] = {}
    misses: dict[str, tuple[int, int]] = {}  # (retrieval misses, assembly misses)
    for name, flow in real["flows"].items():
        contained = 0
        used = 0
        retrieval_misses = 0
        assembly_misses = 0
        for query in queries:
            hits = vector_search(flow.coll, real["query_vectors"][query.text], TOP_K)
            context = flow.assemble(hits, BUDGET_TOKENS)
            assert approx_tokens(context) <= BUDGET_TOKENS
            used += approx_tokens(context)
            if contains_answer(context, query):
                contained += 1
                continue
            unit_field = RETRIEVAL_UNIT_FIELD[name]
            retrieved_units = " \n ".join(h[unit_field] for h in hits)
            if any(p in retrieved_units for p in query.required_phrases):
                assembly_misses += 1  # it was retrieved; assembly lost it
            else:
                retrieval_misses += 1
        results[name] = contained / len(queries)
        tokens[name] = used / len(queries)
        misses[name] = (retrieval_misses, assembly_misses)

    record(
        f"REAL corpus containment (n={len(queries)})",
        "  ".join(f"{name} {rate:.0%}" for name, rate in results.items()),
    )
    record(
        "REAL corpus mean context tokens",
        "  ".join(f"{name} {t:.0f}" for name, t in tokens.items()),
    )
    record(
        "REAL corpus misses (retrieval/assembly)",
        "  ".join(f"{name} {r}/{a}" for name, (r, a) in misses.items()),
    )
    # Recorded, not asserted, except two structural checks: assembly must
    # never lose evidence that stitching received (supachunk's assembly
    # misses should be zero or near it), and supachunk must find something.
    assert results["supachunk"] > 0
    assert misses["supachunk"][1] <= 2, misses


def test_real_corpus_labels_resolve_to_sections(real: dict[str, Any]) -> None:
    """Real markdown has no pages; labels must degrade gracefully and still
    carry the section breadcrumb."""
    flow = real["flows"]["supachunk"]
    query = real["queries"][0]
    hits = vector_search(flow.coll, real["query_vectors"][query.text], TOP_K)
    context = flow.assemble(hits, BUDGET_TOKENS)
    assert "§" in context
