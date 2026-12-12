"""T7 acceptance: known-answer tests for the stats module."""

from __future__ import annotations

import pytest

from h2h.stats import (
    claim_wording,
    curve_area,
    holm,
    mcnemar_exact,
    min_detectable_effect,
    paired_bootstrap,
)


def test_identical_outcomes_give_zero_width_ci_at_zero() -> None:
    outcomes = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
    docs = ["d1", "d1", "d2", "d2", "d3", "d3"]
    ci = paired_bootstrap(outcomes, outcomes, docs, resamples=500)
    assert ci.point == 0.0
    assert (ci.lo, ci.hi) == (0.0, 0.0)
    assert ci.width == 0.0


def test_bootstrap_detects_a_real_gap() -> None:
    a = [1.0] * 40
    b = [1.0] * 10 + [0.0] * 30
    docs = [f"d{i // 4}" for i in range(40)]  # 10 docs, 4 queries each
    ci = paired_bootstrap(a, b, docs, resamples=2000)
    assert ci.point == pytest.approx(0.75)
    assert ci.lo >= 0.5  # clearly above zero (b wins in docs d0-d2 only)


def test_document_clustering_widens_ci_under_doc_correlation() -> None:
    # Outcomes perfectly correlated within documents: 5 docs all-win,
    # 5 docs all-lose. Query-level resampling (unique doc per query)
    # understates the variance; document clustering must not.
    n_docs, per_doc = 10, 10
    a = [1.0 if d < 5 else 0.0 for d in range(n_docs) for _ in range(per_doc)]
    b = [0.5] * (n_docs * per_doc)
    clustered = paired_bootstrap(a, b, [f"d{d}" for d in range(n_docs) for _ in range(per_doc)])
    query_level = paired_bootstrap(a, b, [f"q{i}" for i in range(n_docs * per_doc)])
    assert clustered.width > query_level.width * 2


def test_holm_matches_hand_computed_values() -> None:
    adjusted = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    # sorted: a 0.01*3=0.03; c 0.03*2=0.06; b 0.04*1=0.04 -> monotone 0.06
    assert adjusted["a"] == pytest.approx(0.03)
    assert adjusted["c"] == pytest.approx(0.06)
    assert adjusted["b"] == pytest.approx(0.06)
    assert holm({"only": 0.02}) == {"only": pytest.approx(0.02)}
    assert holm({"x": 0.9, "y": 0.8})["x"] == 1.0  # capped


def test_mcnemar_reuses_m6_implementation() -> None:
    # Known answer from the M6 results: +8/-1 discordant -> p = 0.0391.
    assert mcnemar_exact(8, 1) == pytest.approx(0.0391, abs=1e-4)
    assert mcnemar_exact(0, 0) == 1.0


def test_curve_area_known_answer() -> None:
    import math

    budgets = [120, 240, 480, 800, 1600]
    flat = curve_area(budgets, [1.0] * 5)
    assert flat == pytest.approx(math.log2(1600 / 120))
    assert curve_area(budgets, [0.0] * 5) == 0.0
    # Containment rising with budget scores between the two.
    rising = curve_area(budgets, [0.2, 0.4, 0.6, 0.8, 1.0])
    assert 0.0 < rising < flat
    with pytest.raises(ValueError):
        curve_area([800, 240], [1.0, 1.0])  # must be increasing


def test_min_detectable_effect_shrinks_with_n() -> None:
    small = min_detectable_effect(55, 0.15, simulations=300)
    large = min_detectable_effect(400, 0.15, simulations=300)
    assert 1 <= large < small <= 50


def test_min_detectable_effect_clustering_costs_power() -> None:
    # Review fix: the plain simulation was optimistic; a design effect from
    # document clustering must raise the MDE (C3: 37 queries / 22 docs).
    plain = min_detectable_effect(150, 0.15, simulations=300)
    clustered = min_detectable_effect(150, 0.15, simulations=300, cluster_size=4, icc=0.5)
    assert clustered > plain


def test_claim_wording_rules() -> None:
    from h2h.stats import BootstrapCI

    sup = BootstrapCI(point=0.10, lo=0.02, hi=0.18, resamples=1)
    assert claim_wording(sup, holm_p=0.01, alpha=0.05, ni_margin=8) == "superior"
    # Significant p but CI touching zero is not superior; still non-inferior.
    edge = BootstrapCI(point=0.05, lo=-0.01, hi=0.11, resamples=1)
    assert claim_wording(edge, holm_p=0.01, alpha=0.05, ni_margin=0.08) == "non-inferior (0.08 pp)"
    # CI straddling the margin is inconclusive...
    straddling = BootstrapCI(point=-0.10, lo=-0.20, hi=0.00, resamples=1)
    assert claim_wording(straddling, holm_p=0.30, alpha=0.05, ni_margin=0.08) == "inconclusive"
    # ...but a CI entirely below the margin is a named loss (review fix).
    lost = BootstrapCI(point=-0.20, lo=-0.30, hi=-0.12, resamples=1)
    assert claim_wording(lost, holm_p=0.001, alpha=0.05, ni_margin=0.08) == "inferior"
