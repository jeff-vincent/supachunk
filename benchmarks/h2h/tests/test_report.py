"""T9 acceptance: verdict logic on synthetic fixtures — GO-FULL, GO-NARROW,
NO-GO and the domination rule — plus table/wording generators."""

from __future__ import annotations

from h2h.report import (
    ArmBudgetStats,
    ClaimInputs,
    Comparison,
    containment_table,
    curve_block,
    decide_verdict,
    evaluate_claims,
    render_report,
    stratum_table,
)
from h2h.stats import BootstrapCI


def comp(point: float, lo: float, hi: float, p: float) -> Comparison:
    return Comparison(ci=BootstrapCI(point=point, lo=lo, hi=hi, resamples=1), holm_p=p)


SUPERIOR = comp(0.10, 0.03, 0.17, 0.01)
NON_INFERIOR = comp(0.01, -0.05, 0.07, 0.40)  # lo > -0.08
INFERIOR = comp(-0.15, -0.25, -0.09, 0.01)  # lo < -0.08


def inputs(**overrides: object) -> ClaimInputs:
    base = ClaimInputs(
        c1_containment=NON_INFERIOR,
        c1_token_ratio=0.5,
        c2_vs_best=NON_INFERIOR,
        c2_vs_median=SUPERIOR,
        c3_overall=NON_INFERIOR,
        c3_straddle=SUPERIOR,
        c4_attribution=NON_INFERIOR,
        c4_non_docling_below_or_na=True,
        c5_accuracy=NON_INFERIOR,
        c5_tokens_per_correct_lower=True,
        c5_audit_ok=True,
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def test_go_full_when_c1_c3_c5_hold() -> None:
    data = inputs()
    claims = evaluate_claims(data)
    assert all(claims[c].holds for c in ("C1", "C2", "C3", "C4", "C5"))
    assert decide_verdict(claims, data) == "GO-FULL"


def test_go_narrow_when_c3_fails() -> None:
    data = inputs(c3_straddle=NON_INFERIOR)  # straddle superiority required for C3
    claims = evaluate_claims(data)
    assert claims["C3"].holds is False
    assert decide_verdict(claims, data) == "GO-NARROW"


def test_go_narrow_when_c5_fails() -> None:
    data = inputs(c5_tokens_per_correct_lower=False)
    claims = evaluate_claims(data)
    assert decide_verdict(claims, data) == "GO-NARROW"


def test_c5_audit_gate_blocks_the_claim() -> None:
    # Pre-registered (amendment 14): accuracy alone cannot carry C5 when the
    # judge audit gates failed. A *pending* audit (amendment 17) is holds=None:
    # it cannot support GO, and it is not a failed gate toward NO-GO.
    failed = evaluate_claims(inputs(c5_audit_ok=False))
    assert failed["C5"].holds is False
    assert "audit gates" in failed["C5"].wording
    pending = evaluate_claims(inputs(c5_audit_ok=None))
    assert pending["C5"].holds is None
    assert "PENDING" in pending["C5"].wording
    assert decide_verdict(evaluate_claims(inputs(c5_audit_ok=False)), inputs()) == "GO-NARROW"
    assert decide_verdict(evaluate_claims(inputs(c5_audit_ok=None)), inputs()) == "GO-NARROW"


def test_no_go_when_c1_c2_c5_all_fail() -> None:
    data = inputs(
        c1_token_ratio=0.95,  # fails the 80% token requirement
        c2_vs_best=INFERIOR,
        c5_accuracy=INFERIOR,
    )
    claims = evaluate_claims(data)
    assert claims["C1"].holds is False
    assert claims["C2"].holds is False
    assert claims["C5"].holds is False
    assert decide_verdict(claims, data) == "NO-GO (performance)"


def test_no_go_on_domination_even_when_claims_hold() -> None:
    data = inputs(domination={"li-automerge": True})
    claims = evaluate_claims(data)
    assert claims["C1"].holds is True
    assert decide_verdict(claims, data) == "NO-GO (performance)"


def test_inconclusive_when_neither_c1_nor_c2_hold_but_c5_does() -> None:
    data = inputs(c1_token_ratio=0.95, c2_vs_best=INFERIOR)
    claims = evaluate_claims(data)
    assert claims["C5"].holds is True
    assert decide_verdict(claims, data) == "INCONCLUSIVE"


def test_unevaluated_claims_do_not_go_or_nogo() -> None:
    data = ClaimInputs()  # nothing evaluated
    claims = evaluate_claims(data)
    assert all(c.holds is None for c in claims.values())
    assert decide_verdict(claims, data) == "INCONCLUSIVE"


def test_claim_wording_appears_verbatim_in_report() -> None:
    data = inputs()
    claims = evaluate_claims(data)
    report = render_report(
        revision="r1", claims=claims, verdict=decide_verdict(claims, data), sections=[]
    )
    assert "**Verdict: GO-FULL**" in report
    assert "non-inferior (0.08 pp)" in report  # exact generated wording
    assert "superior" in report


def test_tables_and_curves_render() -> None:
    per_arm = {
        "sc": {800: ArmBudgetStats(0.84, 222), 240: ArmBudgetStats(0.78, 203)},
        "naive": {800: ArmBudgetStats(0.73, 114)},
    }
    table = containment_table(per_arm, [240, 800])
    assert "| sc | 78% (203) | 84% (222) |" in table
    assert "| naive | — | 73% (114) |" in table
    strata = stratum_table({"sc": {"straddle": 0.5, "single": 0.9}, "naive": {"single": 0.8}})
    assert "| sc | 90% | 50% |" in strata
    assert "| naive | 80% | — |" in strata
    curve = curve_block(per_arm, [240, 800])
    assert "sc" in curve and "73%" in curve
