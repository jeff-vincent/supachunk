"""Per-arm tuning on DEV (SPEC 3.3; phase P2).

Each arm declares ``defaults`` and a ``grid`` in ``configs/arms/<arm>.yaml``
(at most 24 configurations; larger cross-products are sampled with a fixed
seed and the sample is logged). The objective is mean strict containment at
the primary budget on DEV, ties broken by lower mean tokens. Tuning reads
DEV only; the winner goes to ``configs/frozen_configs.json`` together with a
sha256 over its canonical JSON, committed before any TEST run (phase P3).
"""

from __future__ import annotations

import hashlib
import itertools
import json
import random
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

H2H_ROOT = Path(__file__).resolve().parent.parent
if str(H2H_ROOT) not in sys.path:
    sys.path.insert(0, str(H2H_ROOT))

import yaml  # noqa: E402

from h2h.gold import GoldItem  # noqa: E402
from h2h.metrics import score_query  # noqa: E402
from h2h.types import Arm, Embedder, PreparedCorpus  # noqa: E402

MAX_CONFIGS = 24
GRID_SAMPLE_SEED = 7
FROZEN_PATH = H2H_ROOT / "configs" / "frozen_configs.json"


#: sc-family variants share sc.yaml; ``expand_to_budget`` is the variant's
#: *identity* (sc+expand = always true), so it is pinned per variant rather
#: than tuned — otherwise sc's winner could silently become sc+expand.
SC_FAMILY_EXPAND: dict[str, bool] = {"sc": False, "sc+expand": True, "sc-sent": False}


def load_arm_config(arm_id: str) -> dict[str, Any]:
    base = "sc" if arm_id in SC_FAMILY_EXPAND else arm_id
    path = H2H_ROOT / "configs" / "arms" / f"{base}.yaml"
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    if arm_id in SC_FAMILY_EXPAND:
        loaded.setdefault("grid", {}).pop("expand_to_budget", None)
        loaded.setdefault("defaults", {})["expand_to_budget"] = SC_FAMILY_EXPAND[arm_id]
    return loaded


def expand_grid(
    defaults: dict[str, Any], grid: dict[str, list[Any]], *, cap: int = MAX_CONFIGS
) -> tuple[list[dict[str, Any]], bool]:
    """All grid configurations over the defaults; fixed-seed sample past the
    cap. Returns (configs, sampled)."""
    keys = sorted(grid)
    combos = [
        dict(zip(keys, values, strict=True))
        for values in itertools.product(*(grid[k] for k in keys))
    ]
    configs = [{**defaults, **combo} for combo in combos]
    if len(configs) <= cap:
        return configs, False
    rng = random.Random(GRID_SAMPLE_SEED)
    return rng.sample(configs, cap), True


def search_plan(
    defaults: dict[str, Any], grid: dict[str, list[Any]], *, budget: int = MAX_CONFIGS
) -> list[dict[str, Any]]:
    """Uniform tuning plan (review fix: identical search procedure and
    evaluation budget for every arm, instead of exhaustive-for-small-grids
    vs 7%-sampled-for-large ones).

    Order: (1) the arm's defaults (snapped onto the grid), (2) a
    one-factor-at-a-time sweep over each grid axis in declared order,
    (3) seeded random fill from the remaining cross-product — exactly
    ``min(budget, |cross-product|)`` configurations per arm, deterministic.
    """

    def key(config: dict[str, Any]) -> str:
        return json.dumps(config, sort_keys=True, default=str)

    start = dict(defaults)
    for axis, values in grid.items():
        if start.get(axis) not in values:
            start[axis] = values[0]
    plan: list[dict[str, Any]] = [start]
    seen = {key(start)}
    for axis, values in grid.items():  # declared order, not alphabetical
        for value in values:
            candidate = {**start, axis: value}
            if key(candidate) not in seen and len(plan) < budget:
                plan.append(candidate)
                seen.add(key(candidate))
    if len(plan) < budget:
        full, _ = expand_grid(defaults, grid, cap=10**9)
        remaining = [c for c in full if key(c) not in seen]
        rng = random.Random(GRID_SAMPLE_SEED)
        rng.shuffle(remaining)
        for candidate in remaining[: budget - len(plan)]:
            plan.append(candidate)
            seen.add(key(candidate))
    return plan


@dataclass
class TuneResult:
    params: dict[str, Any]
    containment: float
    mean_tokens: float


def evaluate_config(
    arm: Arm,
    corpora: Sequence[PreparedCorpus],
    gold_by_corpus: dict[str, list[GoldItem]],
    embedder: Embedder,
    params: dict[str, Any],
    *,
    budget_tokens: int = 800,
) -> TuneResult:
    hits = 0
    total = 0
    tokens = 0
    for corpus in corpora:
        items = gold_by_corpus[corpus.corpus_id]
        arm.build(corpus, embedder, params)
        for item in items:
            result = arm.retrieve(item.query, budget_tokens)
            score = score_query(item, result)
            hits += int(score.strict)
            tokens += score.tokens
            total += 1
    return TuneResult(
        params=params,
        containment=hits / total if total else 0.0,
        mean_tokens=tokens / total if total else 0.0,
    )


def select_best(results: Sequence[TuneResult]) -> TuneResult:
    """Objective: mean containment at the primary budget; tie -> fewer tokens."""
    return max(results, key=lambda r: (r.containment, -r.mean_tokens))


def tune_arm(
    arm_id: str,
    corpora: Sequence[PreparedCorpus],
    gold_by_corpus: dict[str, list[GoldItem]],
    embedder: Embedder,
    *,
    budget_tokens: int = 800,
    eval_budget: int = MAX_CONFIGS,
) -> dict[str, Any]:
    """Run the uniform search plan for one arm and record the best-so-far
    trajectory against evaluation count (review r1.2 item 5: coverage is not
    uniform even when procedure and budget are — the sc grid is 324 wide and
    li-automerge's is 24 — so a still-rising curve at the budget boundary must
    be visible in the tuning report, not hidden behind a single winner)."""
    from h2h.arms import make_arm

    config = load_arm_config(arm_id)
    plan = search_plan(config.get("defaults", {}), config.get("grid", {}), budget=eval_budget)
    results: list[TuneResult] = []
    trajectory: list[dict[str, float]] = []
    best: TuneResult | None = None
    for evaluations, params in enumerate(plan, start=1):
        result = evaluate_config(
            make_arm(arm_id), corpora, gold_by_corpus, embedder, params, budget_tokens=budget_tokens
        )
        results.append(result)
        if best is None or (result.containment, -result.mean_tokens) > (
            best.containment,
            -best.mean_tokens,
        ):
            best = result
        trajectory.append({"evaluations": evaluations, "best_containment": best.containment})
    assert best is not None
    grid_size = len(expand_grid(config.get("defaults", {}), config.get("grid", {}), cap=10**9)[0])
    return {
        "arm": arm_id,
        "best": {
            "params": best.params,
            "containment": best.containment,
            "mean_tokens": best.mean_tokens,
        },
        "evaluations": len(plan),
        "grid_size": grid_size,
        "coverage": len(plan) / grid_size,
        "trajectory": trajectory,
        "still_rising": _still_rising(trajectory),
    }


def _still_rising(trajectory: Sequence[Mapping[str, float]]) -> bool:
    """True when the best-so-far improved in the final quarter of the budget —
    the search may not have converged and the report must say so."""
    if len(trajectory) < 4:
        return False
    cutoff = len(trajectory) - max(1, len(trajectory) // 4)
    return trajectory[-1]["best_containment"] > trajectory[cutoff - 1]["best_containment"]


def freeze(selected: dict[str, dict[str, Any]], path: Path = FROZEN_PATH) -> str:
    """Write frozen_configs.json with a sha256 over its canonical content."""
    canonical = json.dumps(selected, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    path.write_text(
        json.dumps({"sha256": digest, "configs": selected}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return digest


def verify_frozen(path: Path = FROZEN_PATH) -> list[str]:
    """Mismatch list (empty = intact): the recorded sha256 must match the
    configs' canonical JSON."""
    if not path.exists():
        return ["frozen_configs.json missing"]
    data = json.loads(path.read_text(encoding="utf-8"))
    canonical = json.dumps(data.get("configs", {}), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if digest != data.get("sha256"):
        return ["frozen_configs.json sha256 mismatch (configs were edited after freezing)"]
    return []
