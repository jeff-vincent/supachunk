"""M6.1 holdout: a different documentation project (Starlette), used for
final numbers only — nothing is tuned against this set.

Gated behind SUPACHUNK_HOLDOUT=1 to keep the discipline explicit: run it
once per claim revision, record, and do not iterate on it.

Validates on unseen data: (1) the supachunk-vs-naive gap with a paired
test, (2) that the dev-chosen admission floor (0.95) does not collapse
containment, (3) expand_to_budget's provisional dev-set gain.
"""

from __future__ import annotations

import os
from typing import Any

import pytest
from flows import (
    BaselineFlow,
    NeighborExpansionFlow,
    SentenceWindowFlow,
    SupachunkExpandFlow,
    SupachunkFlow,
    SupachunkSentenceFlow,
    contains_answer,
    ensure_vector_index,
    vector_search,
)
from recording import BUDGET_TOKENS, TOP_K, _encoder, record
from stats import paired_comparison, verdict

from supachunk import Chunk, Policy, build_canonical, stitch

pytestmark = pytest.mark.benchmark

DEV_CHOSEN_FLOOR = 0.95  # chosen on dev sets; validated (not tuned) here


@pytest.fixture(scope="module")
def holdout(db: Any, embedder: Any) -> dict[str, Any]:
    if os.environ.get("SUPACHUNK_HOLDOUT") != "1":
        pytest.skip("holdout runs are explicit: set SUPACHUNK_HOLDOUT=1")
    from download_holdout_corpus import DATA_DIR
    from real_corpus import load_markdown_corpus

    gold = DATA_DIR.parent.parent / "holdout_gold.jsonl"
    try:
        docs, queries = load_markdown_corpus(DATA_DIR, gold, "holdout")
    except FileNotFoundError as exc:
        pytest.skip(str(exc))

    canonical = {doc.doc_id: build_canonical(doc.items) for doc in docs}
    for query in queries:
        for phrase in query.required_phrases:
            assert phrase in canonical[query.doc_id].text, (query.doc_id, phrase)

    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")
    baseline = BaselineFlow(db, suffix="_holdout")
    sentence_window = SentenceWindowFlow(db, suffix="_holdout")
    supa = SupachunkFlow(db, suffix="_holdout")
    supa_sent = SupachunkSentenceFlow(db, suffix="_holdout")
    neighbor = NeighborExpansionFlow(db, suffix="_holdout")
    supa_expand = SupachunkExpandFlow(db, suffix="_holdout")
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
    query_vectors = {q.text: v for q, v in zip(queries, vectors, strict=True)}
    flows = {f.name: f for f in (baseline, neighbor, sentence_window, supa, supa_sent, supa_expand)}
    hits = {
        name: {q.text: vector_search(flow.coll, query_vectors[q.text], TOP_K) for q in queries}
        for name, flow in flows.items()
    }
    return {"flows": flows, "queries": queries, "hits": hits}


def test_holdout_final_numbers(holdout: dict[str, Any]) -> None:
    """A no-regression check, not evidence: at n=26 each query is ~4 points
    and McNemar is underpowered, so only directional consistency and the
    absence of collapses are informative here."""
    queries = holdout["queries"]
    n = len(queries)
    for budget in (BUDGET_TOKENS, 240):
        outcomes_at = {
            name: [
                contains_answer(flow.assemble(holdout["hits"][name][q.text], budget), q)
                for q in queries
            ]
            for name, flow in holdout["flows"].items()
        }
        record(
            f"HOLDOUT containment @{budget} (Starlette, n={n})",
            "  ".join(f"{name} {sum(v) / n:.0%}" for name, v in outcomes_at.items()),
        )
        if budget == BUDGET_TOKENS:
            outcomes = outcomes_at
    for a, b in (("supachunk", "baseline"), ("supachunk+expand", "supachunk")):
        wins, losses, p = paired_comparison(outcomes[a], outcomes[b])
        record(
            f"HOLDOUT paired McNemar {a} vs {b}",
            f"+{wins}/-{losses} discordant, p={p:.3f} -> {verdict(p)} (underpowered at n={n})",
        )

    # Dev-chosen floor checked on unseen data: no detectable loss means
    # containment stays within two queries of the unfloored run.
    supa = holdout["flows"]["supachunk"]
    policy = Policy(
        gap=supa.gap,
        budget_tokens=BUDGET_TOKENS,
        relative_score_floor=DEV_CHOSEN_FLOOR,
        max_passages_per_doc=2,
    )
    floored = []
    for q in queries:
        scored = [(Chunk.from_payload(h), h["score"]) for h in holdout["hits"]["supachunk"][q.text]]
        passages = stitch(scored, supa.store, policy)
        floored.append(contains_answer("\n\n".join(p.render() for p in passages), q))
    record(
        f"HOLDOUT floor={DEV_CHOSEN_FLOOR} containment",
        f"{sum(floored) / n:.0%} (unfloored {sum(outcomes['supachunk']) / n:.0%}) "
        f"-> no detectable loss"
        if sum(floored) >= sum(outcomes["supachunk"]) - 2
        else f"{sum(floored) / n:.0%} (unfloored {sum(outcomes['supachunk']) / n:.0%}) -> LOSS",
    )
    assert sum(floored) >= sum(outcomes["supachunk"]) - 2, "dev-chosen floor collapsed on holdout"
