"""Tests for the claims assembly (review r1.2 item 1): synthetic fixtures in,
ClaimInputs/verdict/report out — the full mechanical pass, offline."""

from __future__ import annotations

import pytest

from h2h.claims import PROSE_WEIGHTS, assemble_claims, weighted_containment
from h2h.experiments import QueryRecord
from h2h.report import decide_verdict, evaluate_claims, render_report
from h2h.stats import stratum_weights_per_query, weighted_paired_bootstrap

ARMS_IN_PLAY = ("sc", "naive", "li-window", "li-automerge", "lc-parent", "docling-hybrid")
PROSE_BUDGETS = [120, 240, 480, 800, 1600]


def rec(
    query_id: str,
    arm: str,
    budget: int,
    strict: bool,
    *,
    doc: str,
    stratum: str = "single",
    tokens: int = 200,
    attr: tuple[int, int, int] | None = None,
) -> QueryRecord:
    return QueryRecord(
        query_id=query_id,
        corpus="x",
        doc_id=doc,
        arm=arm,
        budget=budget,
        strict=strict,
        strict_lenient=strict,
        soft=strict,
        tokens=tokens,
        overflowed=False,
        assembly_loss=False,
        retrieval_miss=not strict,
        distractor_exposed=False,
        page_attr_hits=attr[0] if attr else None,
        page_attr_scored=attr[1] if attr else None,
        page_attr_pages=attr[2] if attr else None,
        strata=[stratum] if stratum != "straddle" else ["straddle", "page-break"],
    )


def prose_fixture(*, sc_good: bool = True) -> list[QueryRecord]:
    """40 queries x arms x budgets: sc wins singles clearly when sc_good."""
    records = []
    for i in range(40):
        doc = f"doc{i // 4}"
        stratum = "straddle" if i % 2 else "single"  # 50/50 enriched sample
        for budget in PROSE_BUDGETS:
            for arm in ARMS_IN_PLAY:
                if arm == "sc":
                    strict, tokens = sc_good or stratum == "straddle", 150
                elif arm == "li-automerge":
                    strict, tokens = i % 4 != 0, 400  # ~75%, more tokens
                else:
                    strict, tokens = i % 3 == 0, 300
                records.append(
                    rec(f"q{i}", arm, budget, strict, doc=doc, stratum=stratum, tokens=tokens)
                )
    return records


def pdf_fixture() -> list[QueryRecord]:
    records = []
    for i in range(30):
        doc = f"pdf{i // 3}"
        stratum = "straddle" if i % 3 == 0 else "single"
        for arm in ("sc", "docling-hybrid", "naive"):
            strict = arm == "sc" or (arm == "docling-hybrid" and i % 3 != 0)
            attr = (1, 1, 1) if arm in ("sc", "docling-hybrid") else None
            records.append(rec(f"p{i}", arm, 800, strict, doc=doc, stratum=stratum, attr=attr))
    return records


def test_full_pipeline_assembles_claims_verdict_and_report() -> None:
    inputs, detail = assemble_claims(prose_fixture(), pdf_fixture(), resamples=400)
    # C1: sc (100%) vs best competitor evaluated with the weighted estimand.
    assert inputs.c1_containment is not None
    assert inputs.c1_containment.ci.point > 0
    assert inputs.c1_token_ratio is not None and inputs.c1_token_ratio < 0.8
    # C2: areas computed for every arm, comparisons present.
    assert inputs.c2_vs_best is not None and inputs.c2_vs_median is not None
    assert detail.tables["c2"]["areas"]["sc"] > 0
    # C3: straddle stratum present (sc beats docling-hybrid exactly there).
    assert inputs.c3_overall is not None and inputs.c3_straddle is not None
    assert inputs.c3_straddle.ci.point > 0
    # C4: attribution paired; non-docling arms are N/A.
    assert inputs.c4_attribution is not None
    assert inputs.c4_non_docling_below_or_na is True
    # C5 absent -> not evaluated; verdict still mechanical.
    claims = evaluate_claims(inputs)
    assert claims["C5"].holds is None
    verdict = decide_verdict(claims, inputs)
    assert verdict in ("GO-NARROW", "GO-FULL", "INCONCLUSIVE", "NO-GO (performance)")
    report = render_report(revision="fixture", claims=claims, verdict=verdict, sections=[])
    assert f"**Verdict: {verdict}**" in report and "C1" in report
    # The estimand caveat travels with the numbers.
    assert any("prep-filtered candidate sentences" in n for n in detail.notes)


def test_weighted_inference_differs_from_unweighted() -> None:
    # sc wins straddles only; the enriched sample (50% straddle) would show a
    # big pooled gap, but at 9.8% natural prevalence the weighted diff is small.
    records = prose_fixture(sc_good=False)
    inputs, _ = assemble_claims(records, [], resamples=400)
    sc_800 = [r for r in records if r.arm == "sc" and r.budget == 800]
    raw = sum(r.strict for r in sc_800) / len(sc_800)
    weighted = weighted_containment(sc_800, PROSE_WEIGHTS)
    assert raw == pytest.approx(0.5)  # enriched sample: half the queries hit
    assert weighted is not None and weighted == pytest.approx(0.098, abs=0.001)


def test_weighted_paired_bootstrap_matches_estimand() -> None:
    # a wins only straddles (half the sample); weights push the diff to ~0.098.
    strata = ["straddle" if i % 2 else "single" for i in range(40)]
    a = [1.0 if s == "straddle" else 0.0 for s in strata]
    b = [0.0] * 40
    docs = [f"d{i // 4}" for i in range(40)]
    w = stratum_weights_per_query(strata, weights=PROSE_WEIGHTS)
    ci = weighted_paired_bootstrap(a, b, docs, list(w), resamples=500)
    assert ci.point == pytest.approx(0.098, abs=1e-9)
    assert ci.p_two_sided is not None
    # Identical outcomes: zero-width at 0 with p = 1-ish floor behavior.
    same = weighted_paired_bootstrap(a, a, docs, list(w), resamples=200)
    assert (same.point, same.lo, same.hi) == (0.0, 0.0, 0.0)


def test_domination_rule_fires_only_on_both_budgets_with_fewer_tokens() -> None:
    # li-automerge: higher containment than sc everywhere but MORE tokens ->
    # not domination. naive: lower containment -> not domination.
    records = prose_fixture(sc_good=False)
    inputs, _ = assemble_claims(records, [], resamples=400)
    assert inputs.domination.get("li-automerge") is False
    assert inputs.domination.get("naive") is False
