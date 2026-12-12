"""Tests for the TEST-run statistics path (offline, synthetic records)."""

from __future__ import annotations

import pytest

from h2h.experiments import QueryRecord
from h2h.test_run import comparisons_at_budget, position_stratum, post_stratified_containment


def record(
    query_id: str, arm: str, strict: bool, *, strata: list[str], doc: str = "d0"
) -> QueryRecord:
    return QueryRecord(
        query_id=query_id,
        corpus="test",
        doc_id=doc,
        arm=arm,
        budget=800,
        strict=strict,
        strict_lenient=strict,
        soft=strict,
        tokens=100,
        overflowed=False,
        assembly_loss=False,
        retrieval_miss=not strict,
        distractor_exposed=False,
        page_attr_hits=None,
        page_attr_scored=None,
        page_attr_pages=None,
        strata=strata,
    )


def test_post_stratification_reweights_to_natural_prevalence() -> None:
    # 50/50 sampled mix; perfect on straddles, 60% on singles. Pooled raw
    # containment would be 80%; at 9.8% natural straddle prevalence the
    # estimand must sit near the single rate.
    records = [record(f"s{i}", "sc", i < 6, strata=["single"]) for i in range(10)] + [
        record(f"x{i}", "sc", True, strata=["straddle"]) for i in range(10)
    ]
    value = post_stratified_containment(records, straddle_weight=0.098)
    assert value == pytest.approx(0.902 * 0.6 + 0.098 * 1.0)
    # Review point: the sampled pool would otherwise claim 80%.
    assert sum(r.strict for r in records) / len(records) == pytest.approx(0.8)
    assert position_stratum(["straddle", "page-break"]) == "straddle"
    # Missing a stratum -> None (cannot post-stratify), never a silent pool.
    assert post_stratified_containment([record("a", "sc", True, strata=["single"])]) is None


def test_comparisons_pair_by_query_and_adjust_with_holm() -> None:
    records = []
    for i in range(20):
        doc = f"doc{i // 2}"
        records.append(record(f"q{i}", "sc", i < 16, strata=["single"], doc=doc))
        records.append(record(f"q{i}", "naive", i < 8, strata=["single"], doc=doc))
        records.append(record(f"q{i}", "li-automerge", i < 16, strata=["single"], doc=doc))
    out = comparisons_at_budget(records, 800, resamples=300)
    naive = out["naive"]
    assert naive["n"] == 20 and naive["wins"] == 8 and naive["losses"] == 0
    assert naive["diff"] == pytest.approx(0.4)
    assert 0 <= naive["holm_p"] <= 1 and naive["holm_p"] >= naive["mcnemar_p"]
    tie = out["li-automerge"]
    assert tie["wins"] == 0 and tie["losses"] == 0 and tie["mcnemar_p"] == 1.0
