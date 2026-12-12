"""Context quality across five flows and five query categories.

Flows, ordered by how much machinery they add over raw chunks:

- ``baseline``        raw text, naive chunks, score-ordered join
- ``cleaned-baseline`` supachunk's cleaner + naive chunks (isolates cleaning)
- ``neighbor``         naive chunks + query-time ±1-sequence expansion
                       (parent-document / small-to-big stand-in)
- ``sentence-window``  per-sentence embeddings swapped for ±2-sentence windows
- ``supachunk``        canonical text + spans + stitch()

Assertion policy: hard assertions only for structural guarantees — supachunk
vs the *same-cleaner* control (isolating stitching), and cleanliness. The
neighbor and sentence-window comparisons are recorded without win assertions:
they attack the same fragment problem and are expected to be competitive on
the designed categories.
"""

from __future__ import annotations

from typing import Any

import pytest
from corpus import CATEGORIES, HEADER, BenchQuery
from flows import contains_answer
from recording import record

from supachunk import Chunk, Policy, stitch

pytestmark = pytest.mark.benchmark


@pytest.fixture(scope="module")
def contexts(
    ingested: dict[str, Any], retrievals: dict[str, dict[str, list[dict[str, Any]]]]
) -> dict[str, dict[str, str]]:
    return {
        name: {
            q.text: ingested[name].assemble(retrievals[name][q.text], ingested["budget"])
            for q in ingested["queries"]
        }
        for name in ingested["flow_names"]
    }


def _rates(queries: list[BenchQuery], contexts: dict[str, str]) -> dict[str, float]:
    per_category: dict[str, list[bool]] = {}
    for query in queries:
        ok = contains_answer(contexts[query.text], query)
        per_category.setdefault(query.category, []).append(ok)
    rates = {cat: sum(oks) / len(oks) for cat, oks in per_category.items()}
    rates["overall"] = sum(sum(oks) for oks in per_category.values()) / sum(
        len(oks) for oks in per_category.values()
    )
    return rates


def test_answer_containment_by_category(
    ingested: dict[str, Any], contexts: dict[str, dict[str, str]]
) -> None:
    queries = ingested["queries"]
    rates = {name: _rates(queries, contexts[name]) for name in ingested["flow_names"]}
    for category in [*CATEGORIES, "overall"]:
        record(
            f"containment/{category}",
            "  ".join(f"{name} {rates[name][category]:.0%}" for name in ingested["flow_names"]),
        )

    supa = rates["supachunk"]
    cleaned = rates["cleaned-baseline"]
    # Isolation claim: with cleaning held constant, stitching must still win
    # the designed categories and never lose overall — and the overall win
    # must survive a paired test.
    for category in ("midsentence", "bridge"):
        assert supa[category] >= cleaned[category], (category, rates)
    assert supa["overall"] > cleaned["overall"], rates
    from stats import paired_comparison, verdict

    supa_outcomes = [contains_answer(contexts["supachunk"][q.text], q) for q in queries]
    cleaned_outcomes = [contains_answer(contexts["cleaned-baseline"][q.text], q) for q in queries]
    wins, losses, p = paired_comparison(supa_outcomes, cleaned_outcomes)
    record(
        "paired McNemar supachunk vs cleaned-baseline (synthetic)",
        f"+{wins}/-{losses} discordant, p={p:.4f} -> {verdict(p)}",
    )
    assert p < 0.05, "the designed-corpus stitching win must be significant"
    # Neutral category: parity within one query's worth against every flow.
    tolerance = 1 / max(1, sum(1 for q in queries if q.category == "control"))
    for name in ingested["flow_names"]:
        assert supa["control"] >= rates[name]["control"] - tolerance, (name, rates)


def test_wrong_document_value_confusion(
    ingested: dict[str, Any],
    retrievals: dict[str, dict[str, list[dict[str, Any]]]],
    contexts: dict[str, dict[str, str]],
) -> None:
    """How often does the context carry a different product's value for the
    same attribute? Lower is better for model attribution.

    Context-healing flows (neighbor, sentence-window, supachunk) all surface
    distractor values that cut fragments hid. supachunk's Policy admission
    knobs exist to buy that confusion back; measured here with a relative
    score floor.
    """
    queries = ingested["queries"]

    def confusion_of(contexts_for_flow: dict[str, str]) -> float:
        hits = sum(
            1 for q in queries if any(p in contexts_for_flow[q.text] for p in q.confusable_phrases)
        )
        return hits / len(queries)

    confusion = {name: confusion_of(contexts[name]) for name in ingested["flow_names"]}

    # supachunk with admission knobs, swept over floor strengths: score
    # distributions are model-dependent, so a fixed floor proves nothing.
    supa = ingested["supachunk"]
    sweep: dict[float, tuple[float, float]] = {}
    for floor in (0.90, 0.95, 0.99):
        policy = Policy(
            gap=supa.gap,
            budget_tokens=ingested["budget"],
            relative_score_floor=floor,
            max_passages_per_doc=2,
        )
        floored_contexts: dict[str, str] = {}
        for q in queries:
            scored = [(Chunk.from_payload(h), h["score"]) for h in retrievals["supachunk"][q.text]]
            passages = stitch(scored, supa.store, policy)
            floored_contexts[q.text] = "\n\n".join(p.render() for p in passages)
        sweep[floor] = (
            confusion_of(floored_contexts),
            _rates(queries, floored_contexts)["overall"],
        )

    record(
        "wrong-doc value confusion",
        "  ".join(f"{name} {value:.0%}" for name, value in confusion.items())
        + "  <- improvement opportunity",
    )
    record(
        "admission-knob sweep (floor -> confusion / containment)",
        "  ".join(f"@{floor:.2f} {c:.0%}/{r:.0%}" for floor, (c, r) in sweep.items()),
    )
    # The knobs must offer at least one operating point that cuts confusion
    # below the unfloored level without giving up the stitching win over the
    # same-cleaner control.
    cleaned_overall = _rates(queries, contexts["cleaned-baseline"])["overall"]
    assert any(c < confusion["supachunk"] and r >= cleaned_overall for c, r in sweep.values()), (
        confusion["supachunk"],
        cleaned_overall,
        sweep,
    )


def test_crosspage_answers_stay_free_of_page_furniture(
    ingested: dict[str, Any], contexts: dict[str, dict[str, str]]
) -> None:
    junk = {}
    for name in ingested["flow_names"]:
        junk[name] = sum(
            contexts[name][q.text].count(HEADER) + contexts[name][q.text].count("Page 4 of")
            for q in ingested["queries"]
            if q.category == "crosspage"
        )
    record(
        "furniture inside crosspage contexts",
        "  ".join(f"{name} {count}" for name, count in junk.items()),
    )
    assert junk["supachunk"] == 0
    assert junk["cleaned-baseline"] == 0  # the cleaner, not stitching, removes it


def test_furniture_never_reaches_the_embedder(ingested: dict[str, Any]) -> None:
    stored = {}
    for name, field in (
        ("baseline", "text"),
        ("cleaned-baseline", "text"),
        ("supachunk", "embed_text"),
    ):
        flow = ingested[name]
        stored[name] = sum(
            1
            for chunk in flow.coll.find({}, {"embedding": 0})
            if HEADER in chunk[field] or "Page 1 of" in chunk[field]
        )
    record(
        "furniture in stored chunks",
        "  ".join(f"{name} {count}" for name, count in stored.items()),
    )
    assert stored["supachunk"] == 0
    assert stored["cleaned-baseline"] == 0  # cleaning isolated: same result
    assert stored["baseline"] > 0


def test_hyphenation_artifacts_never_reach_the_embedder(ingested: dict[str, Any]) -> None:
    # The joined phrase can only exist if the line-break hyphen in
    # "per-\nformance operation" was resolved; the attestation word
    # ("performance reviews") planted elsewhere in each doc feeds the
    # conservative cleaner's document vocabulary.
    intact = {}
    for name, field in (
        ("baseline", "text"),
        ("cleaned-baseline", "text"),
        ("supachunk", "embed_text"),
    ):
        flow = ingested[name]
        texts = [chunk[field] for chunk in flow.coll.find({}, {"embedding": 0})]
        intact[name] = sum("performance operation" in t for t in texts)
    record(
        "intact 'performance operation' in stored chunks",
        "  ".join(f"{name} {count}" for name, count in intact.items()),
    )
    assert intact["supachunk"] > 0 and intact["cleaned-baseline"] > 0
    assert intact["baseline"] == 0


def test_no_duplicate_chunk_ids_in_payloads(ingested: dict[str, Any]) -> None:
    """Schema-v2 occurrence ordinals: repeated boilerplate no longer collides,
    so chunk_id-keyed upserts cannot silently drop locations."""
    ids = [c["chunk_id"] for c in ingested["supachunk"].coll.find({}, {"chunk_id": 1})]
    assert len(ids) == len(set(ids)), "duplicate chunk_ids in stored payloads"
    record("duplicate chunk-ids in payloads", f"0/{len(ids)} (schema v2 ordinals)")


def test_supachunk_contexts_carry_source_labels(contexts: dict[str, dict[str, str]]) -> None:
    rendered = list(contexts["supachunk"].values())
    assert all("·" in c and "§" in c for c in rendered if c)
