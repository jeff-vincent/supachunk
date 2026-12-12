"""Claims assembly (review r1.2 item 1 — the blocking gap): per-query records
in, ``ClaimInputs`` out, so the TEST run mechanically produces C1–C5, the
verdict and the report in one pass. No step is written after the tag.

Estimand discipline (amendment r1.2):

- Prose claims (C1, C2, domination) use the **post-stratified weighted paired
  bootstrap** — the inference matches the amended estimand, not the
  straddle-enriched sample. "Natural prevalence" means prevalence among the
  prep-filtered candidate sentences, not among real user questions; that
  caveat travels with every use.
- Holm families follow SPEC section 6: sc vs *each* competitor per claim,
  with the best competitor's adjusted p feeding the claim.
- C5 carries the pre-registered audit gates: human kappa >= 0.7 AND
  cross-vendor kappa >= 0.7, else C5 cannot hold.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from h2h.experiments import QueryRecord
from h2h.report import ClaimInputs, Comparison
from h2h.stats import (
    BootstrapCI,
    curve_area,
    holm,
    stratum_weights_per_query,
    weighted_paired_bootstrap,
)
from h2h.test_run import CLAIM_ARM, COMPETITOR_ARMS, NATURAL_STRADDLE_PREVALENCE, position_stratum

PROSE_WEIGHTS = {"single": 1 - NATURAL_STRADDLE_PREVALENCE, "straddle": NATURAL_STRADDLE_PREVALENCE}
PDF_ARM = "docling-hybrid"


@dataclass
class ClaimDetail:
    """Per-claim numbers for the report body (beyond the wording)."""

    tables: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _by_arm_budget(
    records: Sequence[QueryRecord],
) -> dict[tuple[str, int], dict[str, QueryRecord]]:
    out: dict[tuple[str, int], dict[str, QueryRecord]] = {}
    for record in records:
        out.setdefault((record.arm, record.budget), {})[record.query_id] = record
    return out


def _paired(
    rows_a: Mapping[str, QueryRecord], rows_b: Mapping[str, QueryRecord]
) -> tuple[list[str], list[float], list[float], list[str], list[str]]:
    shared = sorted(set(rows_a) & set(rows_b))
    a = [float(rows_a[q].strict) for q in shared]
    b = [float(rows_b[q].strict) for q in shared]
    docs = [rows_a[q].doc_id for q in shared]
    strata = [position_stratum(rows_a[q].strata) for q in shared]
    return shared, a, b, docs, strata


def weighted_containment(rows: Iterable[QueryRecord], weights: Mapping[str, float]) -> float | None:
    rows = list(rows)
    if not rows:
        return None
    strata = [position_stratum(r.strata) for r in rows]
    if set(weights) - set(strata):
        return None
    w = stratum_weights_per_query(strata, weights=weights)
    values = np.asarray([float(r.strict) for r in rows])
    return float((w * values).sum() / w.sum())


def weighted_mean_tokens(rows: Iterable[QueryRecord], weights: Mapping[str, float]) -> float | None:
    rows = list(rows)
    if not rows:
        return None
    strata = [position_stratum(r.strata) for r in rows]
    if set(weights) - set(strata):
        return None
    w = stratum_weights_per_query(strata, weights=weights)
    values = np.asarray([float(r.tokens) for r in rows])
    return float((w * values).sum() / w.sum())


def _weighted_comparisons(
    by_key: Mapping[tuple[str, int], Mapping[str, QueryRecord]],
    budget: int,
    *,
    weights: Mapping[str, float],
    resamples: int,
    arms: Sequence[str] = COMPETITOR_ARMS,
) -> dict[str, Comparison]:
    """sc vs each competitor: weighted paired bootstrap + Holm across the family."""
    sc_rows = by_key.get((CLAIM_ARM, budget), {})
    cis: dict[str, BootstrapCI] = {}
    pvalues: dict[str, float] = {}
    for arm in arms:
        rows = by_key.get((arm, budget), {})
        shared, a, b, docs, strata = _paired(sc_rows, rows)
        if not shared or set(weights) - set(strata):
            continue
        w = stratum_weights_per_query(strata, weights=weights)
        ci = weighted_paired_bootstrap(a, b, docs, list(w), resamples=resamples)
        cis[arm] = ci
        pvalues[arm] = ci.p_two_sided if ci.p_two_sided is not None else 1.0
    adjusted = holm(pvalues) if pvalues else {}
    return {arm: Comparison(ci=cis[arm], holm_p=adjusted[arm]) for arm in cis}


def _best_competitor(
    by_key: Mapping[tuple[str, int], Mapping[str, QueryRecord]],
    budget: int,
    *,
    weights: Mapping[str, float] | None,
    arms: Sequence[str] = COMPETITOR_ARMS,
) -> str | None:
    """Highest containment on the same data (conservative for supachunk)."""
    best: tuple[float, str] | None = None
    for arm in arms:
        rows = by_key.get((arm, budget), {})
        if not rows:
            continue
        if weights is None:
            value: float | None = sum(r.strict for r in rows.values()) / len(rows)
        else:
            value = weighted_containment(rows.values(), weights)
        if value is not None and (best is None or value > best[0]):
            best = (value, arm)
    return best[1] if best else None


def _curve_areas_bootstrap(
    records: Sequence[QueryRecord],
    budgets: Sequence[int],
    *,
    weights: Mapping[str, float],
    resamples: int,
    seed: int = 7,
) -> tuple[dict[str, float], dict[str, BootstrapCI]]:
    """Per-arm weighted containment-vs-log2(budget) areas (C2), and the
    doc-clustered bootstrap CI of sc's area minus each competitor's."""
    arms = sorted({r.arm for r in records})
    docs = sorted({r.doc_id for r in records})
    # (arm, budget, doc) -> (weight-sum of strict, weight-sum) using per-query
    # post-stratification weights computed once over the full sample per arm/budget.
    weighted: dict[tuple[str, int], tuple[np.ndarray, np.ndarray, list[str]]] = {}
    for arm in arms:
        for budget in budgets:
            rows = [r for r in records if r.arm == arm and r.budget == budget]
            if not rows:
                continue
            strata = [position_stratum(r.strata) for r in rows]
            if set(weights) - set(strata):
                continue
            w = stratum_weights_per_query(strata, weights=weights)
            weighted[(arm, budget)] = (
                w * np.asarray([float(r.strict) for r in rows]),
                w,
                [r.doc_id for r in rows],
            )

    def area_for(arm: str, chosen_docs: Sequence[str] | None) -> float | None:
        values = []
        for budget in budgets:
            entry = weighted.get((arm, budget))
            if entry is None:
                return None
            num, den, row_docs = entry
            if chosen_docs is None:
                values.append(float(num.sum() / den.sum()))
            else:
                total_n = total_d = 0.0
                counts: dict[str, int] = {}
                for doc in chosen_docs:
                    counts[doc] = counts.get(doc, 0) + 1
                for i, doc in enumerate(row_docs):
                    c = counts.get(doc, 0)
                    if c:
                        total_n += c * num[i]
                        total_d += c * den[i]
                if total_d == 0:
                    return None
                values.append(total_n / total_d)
        return curve_area(list(budgets), values)

    areas = {arm: a for arm in arms if (a := area_for(arm, None)) is not None}
    rng = np.random.default_rng(seed)
    cis: dict[str, BootstrapCI] = {}
    sc_area = areas.get(CLAIM_ARM)
    if sc_area is None:
        return areas, cis
    doc_array = np.array(docs, dtype=object)
    for arm in COMPETITOR_ARMS:
        if arm not in areas:
            continue
        samples = []
        for _ in range(resamples):
            chosen = list(rng.choice(doc_array, size=len(docs), replace=True))
            sc_s = area_for(CLAIM_ARM, chosen)
            comp_s = area_for(arm, chosen)
            if sc_s is not None and comp_s is not None:
                samples.append(sc_s - comp_s)
        if not samples:
            continue
        arr = np.asarray(samples)
        lo, hi = np.percentile(arr, [2.5, 97.5])
        below = float(np.mean(arr <= 0))
        above = float(np.mean(arr >= 0))
        p = float(min(1.0, max(2 * min(below, above), 1.0 / len(arr))))
        cis[arm] = BootstrapCI(
            point=sc_area - areas[arm],
            lo=float(lo),
            hi=float(hi),
            resamples=len(samples),
            p_two_sided=p,
        )
    return areas, cis


def assemble_claims(
    prose_records: Sequence[QueryRecord],
    pdf_records: Sequence[QueryRecord],
    *,
    prose_budgets: Sequence[int] = (120, 240, 480, 800, 1600),
    primary_budget: int = 800,
    tight_budget: int = 240,
    resamples: int = 10_000,
    judge_results: Mapping[str, Any] | None = None,
    alpha: float = 0.05,
    ni_margin: float = 0.08,
) -> tuple[ClaimInputs, ClaimDetail]:
    detail = ClaimDetail()
    inputs = ClaimInputs(alpha=alpha, ni_margin=ni_margin)
    prose_by_key = _by_arm_budget(prose_records)
    pdf_by_key = _by_arm_budget(pdf_records)

    # --- C1: prose cost-efficiency at the primary budget ---
    comparisons = _weighted_comparisons(
        prose_by_key, primary_budget, weights=PROSE_WEIGHTS, resamples=resamples
    )
    best = _best_competitor(prose_by_key, primary_budget, weights=PROSE_WEIGHTS)
    if best is not None and best in comparisons:
        inputs.c1_containment = comparisons[best]
        sc_tokens = weighted_mean_tokens(
            prose_by_key.get((CLAIM_ARM, primary_budget), {}).values(), PROSE_WEIGHTS
        )
        best_tokens = weighted_mean_tokens(
            prose_by_key.get((best, primary_budget), {}).values(), PROSE_WEIGHTS
        )
        if sc_tokens is not None and best_tokens:
            inputs.c1_token_ratio = sc_tokens / best_tokens
        detail.tables["c1"] = {
            "best_competitor": best,
            "weighted_containment": {
                arm: weighted_containment(
                    prose_by_key.get((arm, primary_budget), {}).values(), PROSE_WEIGHTS
                )
                for arm in (CLAIM_ARM, *COMPETITOR_ARMS)
            },
            "comparisons": {
                arm: {"diff": c.ci.point, "ci": [c.ci.lo, c.ci.hi], "holm_p": c.holm_p}
                for arm, c in comparisons.items()
            },
        }
        detail.notes.append(
            "C1/C2 are post-stratified to natural straddle prevalence among "
            "prep-filtered candidate sentences (0.098) — not among real user questions."
        )

    # --- C2: budget-curve areas (prose only) ---
    areas, area_cis = _curve_areas_bootstrap(
        [r for r in prose_records if r.budget in prose_budgets],
        prose_budgets,
        weights=PROSE_WEIGHTS,
        resamples=max(1000, resamples // 10),  # the curve bootstrap is 5x the work
    )
    if areas and area_cis:
        competitor_areas = {a: v for a, v in areas.items() if a in COMPETITOR_ARMS}
        if competitor_areas and CLAIM_ARM in areas:
            best_area_arm = max(competitor_areas, key=lambda a: competitor_areas[a])
            median_area = float(np.median(sorted(competitor_areas.values())))
            median_arm = min(competitor_areas, key=lambda a: abs(competitor_areas[a] - median_area))
            pvals = {
                a: (c.p_two_sided if c.p_two_sided is not None else 1.0)
                for a, c in area_cis.items()
            }
            adjusted = holm(pvals)
            if best_area_arm in area_cis:
                inputs.c2_vs_best = Comparison(
                    ci=area_cis[best_area_arm], holm_p=adjusted[best_area_arm]
                )
            if median_arm in area_cis:
                inputs.c2_vs_median = Comparison(
                    ci=area_cis[median_arm], holm_p=adjusted[median_arm]
                )
            detail.tables["c2"] = {
                "areas": areas,
                "best_area_competitor": best_area_arm,
                "median_area_competitor": median_arm,
            }

    # --- C3: PDF containment vs docling-hybrid ---
    sc_pdf = pdf_by_key.get((CLAIM_ARM, primary_budget), {})
    dh_pdf = pdf_by_key.get((PDF_ARM, primary_budget), {})
    shared, a, b, docs, strata = _paired(sc_pdf, dh_pdf)
    if shared:
        uniform = [1.0] * len(shared)
        overall = weighted_paired_bootstrap(a, b, docs, uniform, resamples=resamples)
        inputs.c3_overall = Comparison(
            ci=overall, holm_p=overall.p_two_sided if overall.p_two_sided is not None else 1.0
        )
        straddle_idx = [i for i, s in enumerate(strata) if s == "straddle"]
        if straddle_idx:
            ci = weighted_paired_bootstrap(
                [a[i] for i in straddle_idx],
                [b[i] for i in straddle_idx],
                [docs[i] for i in straddle_idx],
                [1.0] * len(straddle_idx),
                resamples=resamples,
            )
            inputs.c3_straddle = Comparison(
                ci=ci, holm_p=ci.p_two_sided if ci.p_two_sided is not None else 1.0
            )
        detail.tables["c3"] = {"n": len(shared), "n_straddle": len(straddle_idx)}

    # --- C4: page attribution vs docling-hybrid ---
    rates_sc = _attribution_rates(sc_pdf)
    rates_dh = _attribution_rates(dh_pdf)
    shared_q = sorted(set(rates_sc) & set(rates_dh))
    if shared_q:
        ci = weighted_paired_bootstrap(
            [rates_sc[q] for q in shared_q],
            [rates_dh[q] for q in shared_q],
            [sc_pdf[q].doc_id for q in shared_q],
            [1.0] * len(shared_q),
            resamples=resamples,
        )
        inputs.c4_attribution = Comparison(
            ci=ci, holm_p=ci.p_two_sided if ci.p_two_sided is not None else 1.0
        )
        inputs.c4_non_docling_below_or_na = _non_docling_below_or_na(
            pdf_by_key, primary_budget, sc_rate=float(np.mean([rates_sc[q] for q in shared_q]))
        )
        detail.tables["c4"] = {"n": len(shared_q)}

    # --- C5: judge results (present only after E5) ---
    if judge_results is not None:
        inputs.c5_accuracy = _rehydrate_comparison(judge_results.get("accuracy_comparison"))
        inputs.c5_tokens_per_correct_lower = judge_results.get("tokens_per_correct_lower")
        inputs.c5_audit_ok = judge_results.get("audit_ok")

    # --- Domination rule: both prose budgets, containment and tokens ---
    tight = _weighted_comparisons(
        prose_by_key, tight_budget, weights=PROSE_WEIGHTS, resamples=resamples
    )
    for arm in COMPETITOR_ARMS:
        dominated = True
        for budget, comps in ((primary_budget, comparisons), (tight_budget, tight)):
            comp = comps.get(arm)
            sc_tok = weighted_mean_tokens(
                prose_by_key.get((CLAIM_ARM, budget), {}).values(), PROSE_WEIGHTS
            )
            arm_tok = weighted_mean_tokens(
                prose_by_key.get((arm, budget), {}).values(), PROSE_WEIGHTS
            )
            if (
                comp is None
                or sc_tok is None
                or arm_tok is None
                or not (comp.ci.hi < 0 and comp.holm_p < alpha and arm_tok < sc_tok)
            ):
                dominated = False
                break
        inputs.domination[arm] = dominated

    return inputs, detail


def _rehydrate_comparison(value: Any) -> Comparison | None:
    """judge_results.json round-trips Comparison as a plain dict."""
    if value is None or isinstance(value, Comparison):
        return value
    ci = value["ci"]
    return Comparison(
        ci=BootstrapCI(
            point=ci["point"],
            lo=ci["lo"],
            hi=ci["hi"],
            resamples=ci["resamples"],
            p_two_sided=ci.get("p_two_sided"),
        ),
        holm_p=value["holm_p"],
    )


def _attribution_rates(rows: Mapping[str, QueryRecord]) -> dict[str, float]:
    out = {}
    for query_id, record in rows.items():
        if record.page_attr_scored:
            out[query_id] = (record.page_attr_hits or 0) / record.page_attr_scored
    return out


def _non_docling_below_or_na(
    by_key: Mapping[tuple[str, int], Mapping[str, QueryRecord]], budget: int, *, sc_rate: float
) -> bool:
    for arm in COMPETITOR_ARMS:
        if arm == PDF_ARM:
            continue
        rates = _attribution_rates(by_key.get((arm, budget), {}))
        if rates and float(np.mean(list(rates.values()))) > sc_rate:
            return False
    return True
