"""Budget and gap-policy sweeps: where do labels and bridging help or hurt?

Exploratory instrumentation with soft assertions: the point is the recorded
curves. Two known costs probed here:

- labels consume budget, so under tight budgets supachunk pays an overhead the
  naive flow does not;
- aggressive gap bridging splices in text no retrieval scored, so the
  bridged-noise ratio quantifies how much unrequested text each gap setting
  admits.
"""

from __future__ import annotations

from typing import Any

import pytest
from corpus import BenchQuery
from flows import approx_tokens, contains_answer
from recording import record

from supachunk import Chunk, Policy, stitch

pytestmark = pytest.mark.benchmark

BUDGETS = (120, 240, 480, 960)
GAPS = (0, 150, 400, 1200)


def _containment_at_budget(
    ingested: dict[str, Any],
    retrievals: dict[str, dict[str, list[dict[str, Any]]]],
    flow_name: str,
    budget: int,
) -> tuple[float, float]:
    flow = ingested[flow_name]
    queries: list[BenchQuery] = ingested["queries"]
    contained = 0
    tokens_used = 0
    for query in queries:
        context = flow.assemble(retrievals[flow_name][query.text], budget)
        contained += contains_answer(context, query)
        tokens_used += approx_tokens(context)
    return contained / len(queries), tokens_used / len(queries)


def test_containment_under_budget_pressure(
    ingested: dict[str, Any], retrievals: dict[str, dict[str, list[dict[str, Any]]]]
) -> None:
    curves: dict[str, list[tuple[int, float, float]]] = {"baseline": [], "supachunk": []}
    for name in curves:
        for budget in BUDGETS:
            rate, mean_tokens = _containment_at_budget(ingested, retrievals, name, budget)
            curves[name].append((budget, rate, mean_tokens))
    for budget_idx, budget in enumerate(BUDGETS):
        b_rate, b_tok = curves["baseline"][budget_idx][1:]
        s_rate, s_tok = curves["supachunk"][budget_idx][1:]
        record(
            f"budget sweep @{budget} tokens",
            f"baseline {b_rate:.0%} ({b_tok:.0f} tok)  supachunk {s_rate:.0%} ({s_tok:.0f} tok)",
        )
    # At a comfortable budget the designed advantage must hold...
    assert curves["supachunk"][-1][1] > curves["baseline"][-1][1]
    # ...and tightening the budget must never make supachunk *exceed* it.
    for name in curves:
        flow = ingested[name]
        for query in ingested["queries"]:
            context = flow.assemble(retrievals[name][query.text], BUDGETS[0])
            assert approx_tokens(context) <= BUDGETS[0], (name, query.text)


def test_gap_sweep_bridged_noise_ratio(
    ingested: dict[str, Any], retrievals: dict[str, dict[str, list[dict[str, Any]]]]
) -> None:
    """For each gap setting: containment vs the fraction of context characters
    that no retrieved chunk asked for (bridged/snapped filler)."""
    flow = ingested["supachunk"]
    queries: list[BenchQuery] = ingested["queries"]
    for gap in GAPS:
        policy = Policy(gap=gap, budget_tokens=ingested["budget"], snap="sentence")
        contained = 0
        noise_chars = 0
        total_chars = 0
        for query in queries:
            hits = retrievals["supachunk"][query.text]
            scored = [(Chunk.from_payload(h), h["score"]) for h in hits]
            passages = stitch(scored, flow.store, policy)
            context = "\n\n".join(p.render() for p in passages)
            contained += contains_answer(context, query)

            retrieved_chars = sum(len(c.display_text) for c, _ in scored)
            passage_chars = sum(len(p.text) for p in passages)
            noise_chars += max(0, passage_chars - retrieved_chars)
            total_chars += max(1, passage_chars)
        record(
            f"gap sweep @gap={gap}",
            f"containment {contained / len(queries):.0%}  "
            f"bridged-noise {noise_chars / total_chars:.0%} of context",
        )
    # gap=0 still snaps to sentences, so midsentence wins survive; bridging
    # only adds on top. If this fails, bridging regressed containment.
    zero_gap_policy = Policy(gap=0, budget_tokens=ingested["budget"], snap="sentence")
    for query in queries:
        if query.category != "midsentence":
            continue
        hits = retrievals["supachunk"][query.text]
        scored = [(Chunk.from_payload(h), h["score"]) for h in hits]
        passages = stitch(scored, flow.store, zero_gap_policy)
        context = "\n\n".join(p.render() for p in passages)
        if not contains_answer(context, query):
            pytest.fail(f"sentence snapping alone lost: {query.text}")
