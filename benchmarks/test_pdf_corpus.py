"""M6.2 PDF gate: real PDFs, adversarial layout, page-anchored gold.

Corpus (download_pdf_corpus.py): two-column ACL papers with running footers
and hyphenated line breaks (CC-BY 4.0) and a 76-page NIST report with
running headers/footers (public domain). Docling types the furniture; pypdf
raw text — furniture inline, columns interleaved — is what the naive
pipeline ingests, because that is what naive pipelines actually ship.

Flows:
- ``baseline``          pypdf raw text, naive chunks (the real-world naive)
- ``neighbor``          the same + ±1 expansion (fair small-to-big stand-in)
- ``sentence-window``   pypdf raw text, sentence windows
- ``cleaned-baseline``  Docling text, naive chunks — same-parser control
                        separating "better parser" from "supachunk's layer"
- ``supachunk``         Docling items -> canonical text -> spans -> stitch()

Scored: containment @800/@240 (overall and for cross-page straddle gold),
furniture leakage into contexts, page-label accuracy for supachunk's
passages (the others have no page provenance to score — that asymmetry is
the point), paired McNemar vs the naive baseline.

Verdict rule (spec M6.2): baselines failing on furniture/page breaks while
supachunk holds and labels pages correctly is the distinct claim; everyone
fine means the honest conclusion stays "cleaner-plus-labels".
"""

from __future__ import annotations

from typing import Any

import pytest
from flows import (
    BaselineFlow,
    CleanedBaselineFlow,
    NeighborExpansionFlow,
    SentenceWindowFlow,
    SupachunkFlow,
    approx_tokens,
    contains_answer,
    ensure_vector_index,
    vector_search,
)
from recording import BUDGET_TOKENS, TOP_K, _encoder, record
from scoring import evidence_retrieved
from stats import paired_comparison, verdict

from supachunk import Chunk, build_canonical, stitch

pytestmark = pytest.mark.benchmark

TIGHT_BUDGET = 240


@pytest.fixture(scope="module")
def pdf(db: Any, embedder: Any) -> dict[str, Any]:
    pytest.importorskip("docling", reason="pip install docling for the PDF corpus")
    pytest.importorskip("pypdf", reason="pip install pypdf for the naive PDF baseline")
    from pdf_corpus import load_pdf_corpus

    try:
        docs, queries = load_pdf_corpus()
    except FileNotFoundError as exc:
        pytest.skip(str(exc))

    canonical = {doc.doc_id: build_canonical(doc.items) for doc in docs}
    for query in queries:
        target = " ".join(" ".join(query.required_phrases[0].split()).split())
        normalized = " ".join(canonical[query.doc_id].text.split())
        assert target in normalized, (query.doc_id, query.required_phrases)

    furniture_texts = {}
    for doc in docs:
        body_normalized = " ".join(canonical[doc.doc_id].text.split())
        furniture_texts[doc.doc_id] = {
            " ".join(item.text.split())
            for item in doc.items
            if item.item_type.value.startswith("page_")
            and len(item.text.strip()) > 8
            # A furniture string that also occurs in body text (title pages
            # repeat running headers) is not evidence of a leak.
            and " ".join(item.text.split()) not in body_normalized
        }

    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")
    baseline = BaselineFlow(db, suffix="_pdf")
    cleaned = CleanedBaselineFlow(db, suffix="_pdf")
    sentence_window = SentenceWindowFlow(db, suffix="_pdf")
    supa = SupachunkFlow(db, suffix="_pdf")
    neighbor = NeighborExpansionFlow(db, suffix="_pdf")
    baseline.ingest(docs, encode_docs)
    cleaned.ingest(docs, encode_docs)
    sentence_window.ingest(docs, encode_docs)
    supa.ingest(docs, encode_docs)
    neighbor.coll = baseline.coll
    dimensions = len(encode_docs(["probe"])[0])
    for flow in (baseline, cleaned, sentence_window, supa):
        ensure_vector_index(flow.coll, dimensions)

    flows = {f.name: f for f in (baseline, cleaned, neighbor, sentence_window, supa)}
    vectors = encode_query([q.text for q in queries])
    query_vectors = {q.text: v for q, v in zip(queries, vectors, strict=True)}
    hits = {
        name: {q.text: vector_search(flow.coll, query_vectors[q.text], TOP_K) for q in queries}
        for name, flow in flows.items()
    }
    return {
        "flows": flows,
        "docs": docs,
        "queries": queries,
        "hits": hits,
        "furniture": furniture_texts,
    }


def test_pdf_containment_and_furniture(pdf: dict[str, Any]) -> None:
    queries = pdf["queries"]
    n = len(queries)
    straddle = [q for q in queries if q.category == "straddle"]
    outcomes_800: dict[str, list[bool]] = {}
    for budget in (BUDGET_TOKENS, TIGHT_BUDGET):
        rates = {}
        for name, flow in pdf["flows"].items():
            outcomes = [
                contains_answer(flow.assemble(pdf["hits"][name][q.text], budget), q)
                for q in queries
            ]
            rates[name] = sum(outcomes) / n
            if budget == BUDGET_TOKENS:
                outcomes_800[name] = outcomes
        record(
            f"PDF containment @{budget} (n={n})",
            "  ".join(f"{name} {rate:.0%}" for name, rate in rates.items()),
        )

    # Cross-page straddle gold (the spec's cross-page claim).
    straddle_rates = []
    for name, flow in pdf["flows"].items():
        got = sum(
            contains_answer(flow.assemble(pdf["hits"][name][q.text], BUDGET_TOKENS), q)
            for q in straddle
        )
        straddle_rates.append(f"{name} {got}/{len(straddle)}")
    record(f"PDF straddle containment @800 (n={len(straddle)})", "  ".join(straddle_rates))

    # Furniture leakage into assembled contexts, plus miss attribution.
    leaks = {}
    tokens = {}
    misses: dict[str, tuple[int, int]] = {}
    for name, flow in pdf["flows"].items():
        count = 0
        used = 0
        retrieval_misses = 0
        assembly_misses = 0
        for q, contained in zip(queries, outcomes_800[name], strict=True):
            hits = pdf["hits"][name][q.text]
            context = flow.assemble(hits, BUDGET_TOKENS)
            used += approx_tokens(context)
            normalized = " ".join(context.split())
            count += sum(1 for f in pdf["furniture"][q.doc_id] if f in normalized)
            if not contained:
                if all(evidence_retrieved(name, flow, hits, p) for p in q.required_phrases):
                    assembly_misses += 1
                else:
                    retrieval_misses += 1
        leaks[name] = count
        tokens[name] = used / n
        misses[name] = (retrieval_misses, assembly_misses)
    record("PDF furniture leaks in contexts", "  ".join(f"{k} {v}" for k, v in leaks.items()))
    record("PDF mean context tokens @800", "  ".join(f"{k} {v:.0f}" for k, v in tokens.items()))
    record(
        "PDF misses @800 (retrieval/assembly, straddle-aware)",
        "  ".join(f"{name} {r}/{a}" for name, (r, a) in misses.items()),
    )

    wins, losses, p = paired_comparison(outcomes_800["supachunk"], outcomes_800["baseline"])
    record(
        "PDF paired McNemar supachunk vs baseline (whole pipeline)",
        f"+{wins}/-{losses} discordant, p={p:.3f} -> {verdict(p)}",
    )
    # Decomposition: parser effect and layer effect, separately.
    wins, losses, p = paired_comparison(outcomes_800["cleaned-baseline"], outcomes_800["baseline"])
    record(
        "PDF paired McNemar cleaned-baseline vs baseline (parser effect)",
        f"+{wins}/-{losses} discordant, p={p:.3f} -> {verdict(p)}",
    )
    wins, losses, p = paired_comparison(outcomes_800["supachunk"], outcomes_800["cleaned-baseline"])
    record(
        "PDF paired McNemar supachunk vs cleaned-baseline (layer effect)",
        f"+{wins}/-{losses} discordant, p={p:.3f} -> {verdict(p)}",
    )

    # Structural guarantees: typed furniture cannot reach supachunk contexts.
    assert leaks["supachunk"] == 0
    assert leaks["cleaned-baseline"] == 0  # same parser, same cleaner
    assert sum(outcomes_800["supachunk"]) > 0


def test_pdf_page_label_accuracy(pdf: dict[str, Any]) -> None:
    """For queries supachunk contains: does the passage carrying the evidence
    report the gold page? Only supachunk has page provenance to score."""
    supa = pdf["flows"]["supachunk"]
    scored_total = 0
    correct = 0
    for q in pdf["queries"]:
        hits = pdf["hits"]["supachunk"][q.text]
        scored = [(Chunk.from_payload(h), h["score"]) for h in hits]
        passages = stitch(scored, supa.store, supa.policy(BUDGET_TOKENS))
        target = " ".join(q.required_phrases[0].split())
        carrying = [p for p in passages if target in " ".join(p.text.split())]
        if not carrying:
            continue
        scored_total += 1
        if any(set(q.expected_pages) & set(p.pages) for p in carrying):
            correct += 1
    record(
        "PDF page-label accuracy (supachunk, evidence-carrying passages)",
        f"{correct}/{scored_total}",
    )
    assert scored_total > 0
    assert correct / scored_total >= 0.9, "page provenance must match page-anchored gold"


def test_pdf_furniture_is_typed_and_cleaned(pdf: dict[str, Any]) -> None:
    """Docling types furniture into its furniture layer; the canonical build
    must drop every typed item and report the removals. (String absence is
    not the invariant: title pages legitimately repeat running headers.)"""
    typed_total = 0
    for doc in pdf["docs"]:
        canonical = build_canonical(doc.items)
        typed = sum(1 for i in doc.items if i.item_type.value.startswith("page_"))
        removed = sum(
            count
            for rule, count in canonical.cleaning_report.removals_by_rule.items()
            if rule.startswith("furniture.")
        )
        assert removed == typed, (doc.doc_id, removed, typed)
        typed_total += typed
    record("PDF furniture items typed by Docling (all removed)", str(typed_total))
    assert typed_total > 100, "corpus must actually contain furniture"
