"""Statistics (SPEC section 6): exact McNemar (reused from the M6 suite),
document-clustered paired bootstrap, Holm correction, budget-curve area, and
the minimum-detectable-effect simulation printed before any TEST run.

The resampling unit is the **document**, not the query: queries from one
document share retrieval context and are correlated, so query-level
resampling understates variance.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from h2h.corpora import bench_module

__all__ = [
    "BootstrapCI",
    "claim_wording",
    "curve_area",
    "holm",
    "mcnemar_exact",
    "min_detectable_effect",
    "paired_bootstrap",
]


def mcnemar_exact(wins: int, losses: int) -> float:
    """Exact McNemar p-value on discordant pairs (M6 ``benchmarks/stats.py``)."""
    p: float = bench_module("stats").mcnemar_exact_p(wins, losses)
    return p


@dataclass(frozen=True)
class BootstrapCI:
    point: float
    lo: float
    hi: float
    resamples: int

    @property
    def width(self) -> float:
        return self.hi - self.lo


def paired_bootstrap(
    a: Sequence[float],
    b: Sequence[float],
    doc_ids: Sequence[str],
    *,
    resamples: int = 10_000,
    seed: int = 7,
    statistic: Callable[[np.ndarray, np.ndarray], float] | None = None,
) -> BootstrapCI:
    """95% percentile CI for ``statistic(a, b)`` (default: mean(a) - mean(b)),
    resampling documents with replacement (queries stay paired)."""
    if not (len(a) == len(b) == len(doc_ids)):
        raise ValueError("a, b and doc_ids must align per query")
    arr_a = np.asarray(a, dtype=float)
    arr_b = np.asarray(b, dtype=float)
    stat = statistic if statistic is not None else (lambda x, y: float(np.mean(x) - np.mean(y)))

    unique_docs = sorted(set(doc_ids))
    by_doc = {doc: np.flatnonzero(np.asarray(doc_ids, dtype=object) == doc) for doc in unique_docs}
    rng = np.random.default_rng(seed)
    point = stat(arr_a, arr_b)
    samples = np.empty(resamples, dtype=float)
    doc_array = np.array(unique_docs, dtype=object)
    for i in range(resamples):
        chosen = rng.choice(doc_array, size=len(unique_docs), replace=True)
        idx = np.concatenate([by_doc[doc] for doc in chosen])
        samples[i] = stat(arr_a[idx], arr_b[idx])
    lo, hi = np.percentile(samples, [2.5, 97.5])
    return BootstrapCI(point=point, lo=float(lo), hi=float(hi), resamples=resamples)


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values (monotone, capped at 1)."""
    items = sorted(pvalues.items(), key=lambda kv: kv[1])
    m = len(items)
    adjusted: dict[str, float] = {}
    running = 0.0
    for rank, (name, p) in enumerate(items):
        value = min(1.0, (m - rank) * p)
        running = max(running, value)  # enforce monotonicity
        adjusted[name] = running
    return adjusted


def curve_area(budgets: Sequence[int], values: Sequence[float]) -> float:
    """Trapezoid area of ``values`` over log2(budget) (C2's statistic)."""
    if len(budgets) != len(values) or len(budgets) < 2:
        raise ValueError("need aligned budgets and values, at least two points")
    xs = [math.log2(b) for b in budgets]
    if xs != sorted(xs):
        raise ValueError("budgets must be increasing")
    area = 0.0
    for i in range(1, len(xs)):
        area += (xs[i] - xs[i - 1]) * (values[i] + values[i - 1]) / 2
    return area


def min_detectable_effect(
    n_queries: int,
    discordance_rate: float,
    *,
    alpha: float = 0.05,
    power: float = 0.8,
    seed: int = 7,
    simulations: int = 2_000,
    cluster_size: float = 1.0,
    icc: float = 0.0,
) -> float:
    """Smallest containment difference (in points, 0-100) an exact McNemar
    detects with the given power, by simulation. Printed before the TEST run
    so the sample's limits are on record (SPEC section 6).

    Queries cluster within documents, which the plain simulation ignored
    (review fix): ``cluster_size`` (mean queries per document) and ``icc``
    (intra-document correlation) shrink the effective sample by the standard
    design effect ``1 + (m - 1) * icc``. With the defaults the estimate is
    the optimistic unclustered one; pass the real values for pre-run prints.
    """
    design_effect = 1.0 + (cluster_size - 1.0) * icc
    n_effective = max(2, int(round(n_queries / design_effect)))
    rng = np.random.default_rng(seed)
    stats_mod = bench_module("stats")
    for delta_points in range(1, 51):
        delta = delta_points / 100
        if delta > discordance_rate:
            return float(delta_points)  # cannot be exceeded; detectable by construction
        p_win = (discordance_rate + delta) / 2
        p_loss = (discordance_rate - delta) / 2
        hits = 0
        outcomes = rng.choice(
            [1, -1, 0],
            size=(simulations, n_effective),
            p=[p_win, p_loss, 1 - p_win - p_loss],
        )
        for row in outcomes:
            wins = int(np.sum(row == 1))
            losses = int(np.sum(row == -1))
            if stats_mod.mcnemar_exact_p(wins, losses) < alpha:
                hits += 1
        if hits / simulations >= power:
            return float(delta_points)
    return 50.0


def claim_wording(ci: BootstrapCI, holm_p: float, *, alpha: float, ni_margin: float) -> str:
    """The only wording the report may use for a comparison (SPEC section 6,
    amended): 'superior' needs a Holm-adjusted p below alpha AND a CI lower
    bound above zero; 'non-inferior' needs the CI lower bound above -margin;
    'inferior' means the whole CI sits below -margin — a clear loss is named,
    not hidden (review fix); anything else is 'inconclusive'."""
    if holm_p < alpha and ci.lo > 0:
        return "superior"
    if ci.lo > -ni_margin:
        return f"non-inferior ({ni_margin:g} pp)"
    if ci.hi < -ni_margin:
        return "inferior"
    return "inconclusive"
