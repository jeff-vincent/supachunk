"""Report generation (T9): tables, curves, per-stratum results, and the
verdict — computed mechanically from SPEC section 1. Every number in a
report comes from here, and prose may not exceed the generated wording
(SPEC 12.6). Borderline results are not interpreted, they are printed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from h2h.stats import BootstrapCI, claim_wording

Verdict = Literal["GO-FULL", "GO-NARROW", "NO-GO (performance)", "INCONCLUSIVE"]


@dataclass(frozen=True)
class Comparison:
    """One supachunk-vs-competitor comparison on one measure (proportions)."""

    ci: BootstrapCI  # supachunk minus competitor
    holm_p: float

    def wording(self, *, alpha: float, ni_margin: float) -> str:
        return claim_wording(self.ci, self.holm_p, alpha=alpha, ni_margin=ni_margin)

    def non_inferior(self, ni_margin: float) -> bool:
        return self.ci.lo > -ni_margin

    def superior(self, *, alpha: float) -> bool:
        return self.holm_p < alpha and self.ci.lo > 0


@dataclass(frozen=True)
class ArmBudgetStats:
    """One arm at one budget (containment as proportion, mean tokens)."""

    containment: float
    mean_tokens: float


@dataclass
class ClaimInputs:
    """Everything the section-1.1 claims need, already paired and adjusted."""

    alpha: float = 0.05
    ni_margin: float = 0.08  # proportions, = 8 percentage points

    # C1 prose cost-efficiency: vs best competitor at 800 on TEST-PROSE.
    c1_containment: Comparison | None = None
    c1_token_ratio: float | None = None  # supachunk tokens / best competitor tokens

    # C2 budget robustness: curve areas (prose only, A2).
    c2_vs_best: Comparison | None = None
    c2_vs_median: Comparison | None = None

    # C3 PDF containment: vs docling-hybrid.
    c3_overall: Comparison | None = None
    c3_straddle: Comparison | None = None

    # C4 page attribution: vs docling-hybrid; other arms N/A or below.
    c4_attribution: Comparison | None = None
    c4_non_docling_below_or_na: bool | None = None

    # C5 answer quality at 800.
    c5_accuracy: Comparison | None = None
    c5_tokens_per_correct_lower: bool | None = None
    # Pre-registered audit gates (amendment r1.2): human kappa >= 0.7 AND
    # cross-vendor kappa >= 0.7, else C5 cannot hold regardless of accuracy.
    c5_audit_ok: bool | None = None

    # Domination rule: per competitor, at BOTH budgets — higher containment
    # AND fewer tokens, each Holm p < alpha.
    domination: dict[str, bool] = field(default_factory=dict)


@dataclass(frozen=True)
class ClaimResult:
    claim_id: str
    holds: bool | None  # None = not evaluated (missing inputs)
    wording: str


def evaluate_claims(inputs: ClaimInputs) -> dict[str, ClaimResult]:
    a, m = inputs.alpha, inputs.ni_margin
    results: dict[str, ClaimResult] = {}

    if inputs.c1_containment is None or inputs.c1_token_ratio is None:
        results["C1"] = ClaimResult("C1", None, "not evaluated")
    else:
        ni = inputs.c1_containment.non_inferior(m)
        cheap = inputs.c1_token_ratio <= 0.8
        results["C1"] = ClaimResult(
            "C1",
            ni and cheap,
            f"containment {inputs.c1_containment.wording(alpha=a, ni_margin=m)}; "
            f"tokens at {inputs.c1_token_ratio:.0%} of best competitor "
            f"({'<= 80%' if cheap else '> 80%'})",
        )

    if inputs.c2_vs_best is None or inputs.c2_vs_median is None:
        results["C2"] = ClaimResult("C2", None, "not evaluated")
    else:
        holds = inputs.c2_vs_best.non_inferior(m) and inputs.c2_vs_median.superior(alpha=a)
        results["C2"] = ClaimResult(
            "C2",
            holds,
            f"curve area vs best {inputs.c2_vs_best.wording(alpha=a, ni_margin=m)}; "
            f"vs median {inputs.c2_vs_median.wording(alpha=a, ni_margin=m)}",
        )

    if inputs.c3_overall is None or inputs.c3_straddle is None:
        results["C3"] = ClaimResult("C3", None, "not evaluated")
    else:
        holds = inputs.c3_overall.non_inferior(m) and inputs.c3_straddle.superior(alpha=a)
        results["C3"] = ClaimResult(
            "C3",
            holds,
            f"PDF overall {inputs.c3_overall.wording(alpha=a, ni_margin=m)}; "
            f"straddle {inputs.c3_straddle.wording(alpha=a, ni_margin=m)}",
        )

    if inputs.c4_attribution is None or inputs.c4_non_docling_below_or_na is None:
        results["C4"] = ClaimResult("C4", None, "not evaluated")
    else:
        holds = inputs.c4_attribution.non_inferior(m) and inputs.c4_non_docling_below_or_na
        results["C4"] = ClaimResult(
            "C4",
            holds,
            f"attribution {inputs.c4_attribution.wording(alpha=a, ni_margin=m)}; "
            f"non-Docling arms below or N/A: {inputs.c4_non_docling_below_or_na}",
        )

    if inputs.c5_accuracy is None or inputs.c5_tokens_per_correct_lower is None:
        results["C5"] = ClaimResult("C5", None, "not evaluated")
    elif inputs.c5_audit_ok is None:
        # Accuracy measured but the audit gates have not run (the human audit
        # is pending): C5 is not held, but it must not count as *failed* for
        # the NO-GO triple — a missing audit is not evidence of inferiority.
        results["C5"] = ClaimResult(
            "C5",
            None,
            f"accuracy {inputs.c5_accuracy.wording(alpha=a, ni_margin=m)}; "
            f"tokens-per-correct lower: {inputs.c5_tokens_per_correct_lower}; "
            "judge audit gates PENDING (human audit not yet performed)",
        )
    else:
        holds = (
            inputs.c5_accuracy.non_inferior(m)
            and inputs.c5_tokens_per_correct_lower
            and inputs.c5_audit_ok
        )
        audit_note = "passed" if inputs.c5_audit_ok else "FAILED"
        results["C5"] = ClaimResult(
            "C5",
            holds,
            f"accuracy {inputs.c5_accuracy.wording(alpha=a, ni_margin=m)}; "
            f"tokens-per-correct lower: {inputs.c5_tokens_per_correct_lower}; "
            f"judge audit gates (human and cross-vendor kappa >= 0.7): {audit_note}",
        )
    return results


def decide_verdict(claims: Mapping[str, ClaimResult], inputs: ClaimInputs) -> Verdict:
    """SPEC 1.2, applied mechanically. Unevaluated claims count as not held
    for GO decisions and as failed for the NO-GO triple only when evaluated.
    """

    def held(claim_id: str) -> bool:
        return claims[claim_id].holds is True

    def failed(claim_id: str) -> bool:
        return claims[claim_id].holds is False

    dominated = any(inputs.domination.values())
    if dominated or (failed("C1") and failed("C2") and failed("C5")):
        return "NO-GO (performance)"
    if held("C1") or held("C2"):
        if held("C3") and held("C5"):
            return "GO-FULL"
        return "GO-NARROW"
    return "INCONCLUSIVE"


# --- tables and curves (markdown; pure functions over simple mappings) ---


def containment_table(
    per_arm: Mapping[str, Mapping[int, ArmBudgetStats]], budgets: Sequence[int]
) -> str:
    header = "| arm | " + " | ".join(f"@{b} (tokens)" for b in budgets) + " |"
    sep = "|---" * (len(budgets) + 1) + "|"
    rows = []
    for arm_id, stats in per_arm.items():
        cells = []
        for budget in budgets:
            s = stats.get(budget)
            cells.append("—" if s is None else f"{s.containment:.0%} ({s.mean_tokens:.0f})")
        rows.append(f"| {arm_id} | " + " | ".join(cells) + " |")
    return "\n".join([header, sep, *rows])


def stratum_table(per_arm_per_stratum: Mapping[str, Mapping[str, float]]) -> str:
    strata = sorted({s for row in per_arm_per_stratum.values() for s in row})
    header = "| arm | " + " | ".join(strata) + " |"
    sep = "|---" * (len(strata) + 1) + "|"
    rows = []
    for arm_id, by_stratum in per_arm_per_stratum.items():
        cells = [f"{by_stratum[s]:.0%}" if s in by_stratum else "—" for s in strata]
        rows.append(f"| {arm_id} | " + " | ".join(cells) + " |")
    return "\n".join([header, sep, *rows])


def curve_block(per_arm: Mapping[str, Mapping[int, ArmBudgetStats]], budgets: Sequence[int]) -> str:
    """Containment-vs-budget as a plain block (plotting is a reader concern)."""
    lines = ["budget " + " ".join(f"{b:>6d}" for b in budgets)]
    for arm_id, stats in per_arm.items():
        cells = [f"{stats[b].containment:6.0%}" if b in stats else "     —" for b in budgets]
        lines.append(f"{arm_id:>14s} " + " ".join(cells))
    return "\n".join(lines)


def render_report(
    *,
    revision: str,
    claims: Mapping[str, ClaimResult],
    verdict: Verdict,
    sections: Sequence[tuple[str, str]],
) -> str:
    out = [f"# H2H report {revision}", "", f"**Verdict: {verdict}**", "", "## Claims", ""]
    for claim in claims.values():
        status = {True: "HOLDS", False: "FAILS", None: "NOT EVALUATED"}[claim.holds]
        out.append(f"- **{claim.claim_id}** — {status}: {claim.wording}")
    for title, body in sections:
        out += ["", f"## {title}", "", body]
    out.append("")
    return "\n".join(out)
