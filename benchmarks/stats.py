"""Paired significance testing for per-query benchmark outcomes.

Flows are compared on the *same* queries, so the right test is McNemar's on
the discordant pairs — computed exactly (binomial, no normal approximation,
no scipy). A comparison is only claimable when it survives this test.
"""

from __future__ import annotations

from math import comb


def mcnemar_exact_p(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value.

    ``b``: queries flow A got right and flow B got wrong.
    ``c``: queries flow A got wrong and flow B got right.
    """
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(comb(n, i) for i in range(k + 1)) * 0.5**n
    return min(1.0, 2 * tail)


def paired_comparison(outcomes_a: list[bool], outcomes_b: list[bool]) -> tuple[int, int, float]:
    """Return (b, c, p) for two aligned per-query outcome vectors."""
    if len(outcomes_a) != len(outcomes_b):
        raise ValueError("outcome vectors must be aligned")
    b = sum(1 for x, y in zip(outcomes_a, outcomes_b, strict=True) if x and not y)
    c = sum(1 for x, y in zip(outcomes_a, outcomes_b, strict=True) if not x and y)
    return b, c, mcnemar_exact_p(b, c)


def verdict(p: float, alpha: float = 0.05) -> str:
    return "significant" if p < alpha else "comparable (not significant)"
