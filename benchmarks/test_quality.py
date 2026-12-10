"""Context quality across five designed categories, plus cleanliness and
attribution metrics.

Assertion policy: hard assertions only where supachunk has a structural
guarantee (designed-win categories, cleanliness). The adversarial categories
(*footnote*) and neutral ones (*control*) are recorded and lightly bounded so
regressions surface without overclaiming.
"""

from __future__ import annotations

from typing import Any

import pytest
from corpus import CATEGORIES, HEADER, BenchQuery
from flows import contains_answer

from conftest import record

pytestmark = pytest.mark.benchmark


def _contexts(
    ingested: dict[str, Any],
    retrievals: dict[str, dict[str, list[dict[str, Any]]]],
    flow_name: str,
) -> dict[str, str]:
    flow = ingested[flow_name]
    return {
        q.text: flow.assemble(retrievals[flow_name][q.text], ingested["budget"])
        for q in ingested["queries"]
    }


@pytest.fixture(scope="module")
def contexts(
    ingested: dict[str, Any], retrievals: dict[str, dict[str, list[dict[str, Any]]]]
) -> dict[str, dict[str, str]]:
    return {name: _contexts(ingested, retrievals, name) for name in ("baseline", "supachunk")}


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
    base = _rates(queries, contexts["baseline"])
    supa = _rates(queries, contexts["supachunk"])
    for category in [*CATEGORIES, "overall"]:
        record(
            f"containment/{category}",
            f"baseline {base[category]:.0%}  supachunk {supa[category]:.0%}",
        )

    # Designed-win categories: same hits, so supachunk must strictly dominate.
    for category in ("midsentence", "bridge"):
        assert supa[category] >= base[category], (category, base, supa)
    assert supa["overall"] > base["overall"], (base, supa)

    # Neutral category: supachunk must not regress single-chunk answers by
    # more than one query's worth (labels/snapping must stay harmless).
    tolerance = 1 / max(1, len([q for q in queries if q.category == "control"]))
    assert supa["control"] >= base["control"] - tolerance, (base, supa)

    # Adversarial category: recorded only. Supachunk refuses to bridge into
    # footnotes by design; parity or loss here motivates P2 footnote linking.
    record(
        "containment/footnote (adversarial)",
        f"baseline {base['footnote']:.0%}  supachunk {supa['footnote']:.0%}"
        + ("  <- improvement opportunity" if supa["footnote"] <= base["footnote"] else ""),
    )


def test_wrong_document_value_confusion(
    ingested: dict[str, Any],
    retrievals: dict[str, dict[str, list[dict[str, Any]]]],
    contexts: dict[str, dict[str, str]],
) -> None:
    """How often does the context carry a *different* product's value for the
    same attribute? Lower is better for model attribution.

    Finding (kept as a recorded metric, not an assertion): supachunk shows
    *higher* confusion than the baseline. Snapping/bridging completes
    sentences for wrong-document hits too, revealing their values, while the
    baseline's cut fragments accidentally hide them. Candidate improvements:
    a score-floor or per-document passage cap in Policy. Labels mitigate the
    damage by attributing every passage.
    """
    confusion = {}
    for name in ("baseline", "supachunk"):
        hits_with_confusion = 0
        for query in ingested["queries"]:
            context = contexts[name][query.text]
            if any(phrase in context for phrase in query.confusable_phrases):
                hits_with_confusion += 1
                # Structural sanity: stitching never fabricates text, so any
                # foreign value must come from a retrieved foreign chunk.
                foreign_docs = {h["doc_id"] for h in retrievals[name][query.text]} - {query.doc_id}
                assert foreign_docs, (name, query.text)
        confusion[name] = hits_with_confusion / len(ingested["queries"])
    flag = "  <- improvement opportunity" if confusion["supachunk"] > confusion["baseline"] else ""
    record(
        "wrong-doc value confusion",
        f"baseline {confusion['baseline']:.0%}  supachunk {confusion['supachunk']:.0%}{flag}",
    )


def test_crosspage_answers_stay_free_of_page_furniture(
    ingested: dict[str, Any], contexts: dict[str, dict[str, str]]
) -> None:
    """When an answer spans a page break, the naive flow interleaves headers
    and footers with the answer text; supachunk's canonical text cannot."""
    junk = {"baseline": 0, "supachunk": 0}
    for name in junk:
        for query in ingested["queries"]:
            if query.category != "crosspage":
                continue
            context = contexts[name][query.text]
            junk[name] += context.count(HEADER) + context.count("Page 4 of")
    record(
        "furniture inside crosspage contexts",
        f"baseline {junk['baseline']}  supachunk {junk['supachunk']}",
    )
    assert junk["supachunk"] == 0


def test_furniture_never_reaches_the_embedder(ingested: dict[str, Any]) -> None:
    stored = {}
    for name, field in (("baseline", "text"), ("supachunk", "embed_text")):
        flow = ingested[name]
        stored[name] = sum(
            1
            for chunk in flow.coll.find({}, {"embedding": 0})
            if HEADER in chunk[field] or "Page 1 of" in chunk[field]
        )
    record(
        "furniture in stored chunks",
        f"baseline {stored['baseline']}  supachunk {stored['supachunk']}",
    )
    assert stored["supachunk"] == 0
    assert stored["baseline"] > 0


def test_hyphenation_artifacts_never_reach_the_embedder(ingested: dict[str, Any]) -> None:
    intact = {}
    for name, field in (("baseline", "text"), ("supachunk", "embed_text")):
        flow = ingested[name]
        texts = [chunk[field] for chunk in flow.coll.find({}, {"embedding": 0})]
        intact[name] = sum("performance" in t for t in texts)
        if name == "supachunk":
            assert not any("per-\nformance" in t for t in texts)
    record(
        "intact 'performance' in stored chunks",
        f"baseline {intact['baseline']}  supachunk {intact['supachunk']}",
    )
    assert intact["supachunk"] > 0
    assert intact["baseline"] == 0


def test_supachunk_contexts_carry_source_labels(contexts: dict[str, dict[str, str]]) -> None:
    rendered = list(contexts["supachunk"].values())
    assert all("·" in c and "§" in c for c in rendered if c)
