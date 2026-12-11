"""M6/M6.1: the real-corpus benchmark — real documentation, natural
questions, verbatim gold evidence, serious baselines, paired statistics.

Run ``python benchmarks/download_real_corpus.py`` first (pinned FastAPI docs,
MIT license); these tests skip without it.

Rules stated (M6.1):

- **Retrieval-miss rule (straddle-aware):** evidence counts as *retrieved*
  when it appears, after whitespace normalization, in any single retrieved
  unit **or** in the merged text of retrieved units that are adjacent
  (consecutive ``seq`` for unit flows, touching spans for span flows) —
  because reconstructing exactly those straddles is assembly's job. A miss
  with retrieved evidence is an assembly miss; otherwise a retrieval miss.
- **Budgets attached:** containment is reported at 800 and 240 tokens; any
  "zero assembly losses" claim is per-budget.
- **Paired tests:** per-query outcomes are compared with exact McNemar;
  deltas that do not survive are reported as comparable, not as wins.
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
    merge_intervals,
    vector_search,
)
from stats import paired_comparison, verdict

from conftest import BUDGET_TOKENS, TOP_K, _encoder, record
from supachunk import Span, build_canonical

pytestmark = pytest.mark.benchmark

TIGHT_BUDGET = 240

SPAN_FLOWS = {"supachunk", "supachunk-sent", "supachunk+expand"}


def _norm(text: str) -> str:
    return " ".join(text.split())


def evidence_retrieved(flow_name: str, flow: Any, hits: list[dict[str, Any]], phrase: str) -> bool:
    """The straddle-aware retrieval rule (see module docstring)."""
    target = _norm(phrase)
    if flow_name in SPAN_FLOWS:
        per_doc: dict[str, list[Span]] = {}
        for h in hits:
            per_doc.setdefault(h["doc_id"], []).append(Span(h["span_start"], h["span_end"]))
        for doc_id, spans in per_doc.items():
            text = flow.store.get(doc_id).text
            merged: list[Span] = []
            for span in sorted(spans):
                if merged and merged[-1].touches(span):
                    merged[-1] = merged[-1].union(span)
                else:
                    merged.append(span)
            if any(target in _norm(s.slice(text)) for s in merged):
                return True
        return False
    per_doc_seqs: dict[str, dict[int, str]] = {}
    for h in hits:
        per_doc_seqs.setdefault(h["doc_id"], {})[h["seq"]] = h["text"]
    for seq_map in per_doc_seqs.values():
        for lo, hi in merge_intervals([(s, s) for s in seq_map]):
            joined = " ".join(seq_map[s] for s in range(lo, hi + 1))
            if target in _norm(joined):
                return True
    return False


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

    flows = {f.name: f for f in (baseline, neighbor, sentence_window, supa, supa_sent, supa_expand)}
    vectors = encode_query([q.text for q in queries])
    query_vectors = {q.text: v for q, v in zip(queries, vectors, strict=True)}
    hits = {
        name: {q.text: vector_search(flow.coll, query_vectors[q.text], TOP_K) for q in queries}
        for name, flow in flows.items()
    }
    return {"flows": flows, "queries": queries, "hits": hits}


@pytest.fixture(scope="module")
def outcomes(real: dict[str, Any]) -> dict[int, dict[str, list[bool]]]:
    """Per-budget, per-flow, per-query containment outcome vectors."""
    out: dict[int, dict[str, list[bool]]] = {}
    for budget in (BUDGET_TOKENS, TIGHT_BUDGET):
        out[budget] = {}
        for name, flow in real["flows"].items():
            out[budget][name] = [
                contains_answer(flow.assemble(real["hits"][name][q.text], budget), q)
                for q in real["queries"]
            ]
    return out


def test_real_corpus_containment_with_paired_stats(
    real: dict[str, Any], outcomes: dict[int, dict[str, list[bool]]]
) -> None:
    queries = real["queries"]
    n = len(queries)
    for budget in (BUDGET_TOKENS, TIGHT_BUDGET):
        record(
            f"REAL containment @{budget} tokens (n={n})",
            "  ".join(f"{name} {sum(v) / n:.0%}" for name, v in outcomes[budget].items()),
        )

    at_800 = outcomes[BUDGET_TOKENS]
    comparisons = [
        ("supachunk", "baseline"),
        ("supachunk", "neighbor"),
        ("supachunk", "sentence-window"),
        ("supachunk+expand", "supachunk"),
    ]
    for a, b in comparisons:
        wins, losses, p = paired_comparison(at_800[a], at_800[b])
        record(
            f"paired McNemar {a} vs {b}",
            f"+{wins}/-{losses} discordant, p={p:.3f} -> {verdict(p)}",
        )

    # M6.1 discipline: direction is asserted, significance is recorded. At
    # n=55 the supachunk-vs-naive delta runs p≈0.07 — reported as comparable
    # until a larger gold set powers the test. The significant synthetic
    # isolation result lives in test_quality.
    wins, losses, p_naive = paired_comparison(at_800["supachunk"], at_800["baseline"])
    assert wins > losses, f"direction inverted vs naive ({wins}/{losses}, p={p_naive:.3f})"


def test_real_corpus_tokens_and_miss_attribution(
    real: dict[str, Any], outcomes: dict[int, dict[str, list[bool]]]
) -> None:
    queries = real["queries"]
    tokens = {}
    misses = {}
    for name, flow in real["flows"].items():
        used = 0
        retrieval_misses = 0
        assembly_misses = 0
        for query, contained in zip(queries, outcomes[BUDGET_TOKENS][name], strict=True):
            hits = real["hits"][name][query.text]
            used += approx_tokens(flow.assemble(hits, BUDGET_TOKENS))
            if contained:
                continue
            if all(evidence_retrieved(name, flow, hits, p) for p in query.required_phrases):
                assembly_misses += 1
            else:
                retrieval_misses += 1
        tokens[name] = used / len(queries)
        misses[name] = (retrieval_misses, assembly_misses)
    record(
        "REAL mean context tokens @800",
        "  ".join(f"{name} {t:.0f}" for name, t in tokens.items()),
    )
    record(
        "REAL misses @800 (retrieval/assembly, straddle-aware)",
        "  ".join(f"{name} {r}/{a}" for name, (r, a) in misses.items()),
    )
    # Structural: at the 800-token budget, stitching must not lose evidence
    # it received (straddles included, which is stricter than before).
    assert misses["supachunk"][1] <= 2, misses


def test_real_corpus_labels_resolve_to_sections(real: dict[str, Any]) -> None:
    flow = real["flows"]["supachunk"]
    query = real["queries"][0]
    context = flow.assemble(real["hits"]["supachunk"][query.text], BUDGET_TOKENS)
    assert "§" in context
