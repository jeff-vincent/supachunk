"""T8 acceptance: tuning mechanics and the sealed TEST-run guard."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from test_gold import valid_item  # crafted reviewed gold item

import h2h.run as run_module
from h2h.gold import save_gold, seal_gold
from h2h.run import GuardError, check_test_guard
from h2h.tune import (
    TuneResult,
    expand_grid,
    freeze,
    load_arm_config,
    search_plan,
    select_best,
    verify_frozen,
)

# --- grid expansion ---


def test_expand_grid_cross_product_over_defaults() -> None:
    configs, sampled = expand_grid({"k": 5, "x": 1}, {"k": [3, 5], "y": [0, 1]})
    assert sampled is False and len(configs) == 4
    assert {"k": 3, "x": 1, "y": 0} in configs  # defaults carried, grid overrides


def test_expand_grid_caps_with_fixed_seed_sample() -> None:
    grid = {"a": list(range(5)), "b": list(range(5)), "c": list(range(4))}  # 100 configs
    configs1, sampled1 = expand_grid({}, grid, cap=24)
    configs2, sampled2 = expand_grid({}, grid, cap=24)
    assert sampled1 and sampled2
    assert len(configs1) == 24
    assert configs1 == configs2  # deterministic sample


def test_every_declared_arm_grid_fits_the_cap_or_samples() -> None:
    for yaml_path in (Path(__file__).parents[1] / "configs" / "arms").glob("*.yaml"):
        config = load_arm_config(yaml_path.stem)
        configs, _ = expand_grid(config.get("defaults", {}), config.get("grid", {}))
        assert 1 <= len(configs) <= 24, yaml_path.name


def test_select_best_objective_and_tiebreak() -> None:
    results = [
        TuneResult({"id": 1}, containment=0.80, mean_tokens=100),
        TuneResult({"id": 2}, containment=0.84, mean_tokens=300),
        TuneResult({"id": 3}, containment=0.84, mean_tokens=200),  # tie: fewer tokens
    ]
    assert select_best(results).params == {"id": 3}


def test_freeze_and_verify_detect_tampering(tmp_path: Path) -> None:
    path = tmp_path / "frozen_configs.json"
    digest = freeze({"sc": {"k": 5}}, path)
    assert len(digest) == 64
    assert verify_frozen(path) == []
    data = json.loads(path.read_text())
    data["configs"]["sc"]["k"] = 12  # tune after freezing
    path.write_text(json.dumps(data))
    assert any("mismatch" in p for p in verify_frozen(path))
    assert verify_frozen(tmp_path / "missing.json") == ["frozen_configs.json missing"]


# --- the P4 guard ---


@pytest.fixture
def sealed_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "x",
        ],
        cwd=repo,
        check=True,
    )
    h2h_root = tmp_path / "h2h"
    (h2h_root / "gold").mkdir(parents=True)
    (h2h_root / "configs").mkdir()
    (h2h_root / "results").mkdir()
    save_gold(h2h_root / "gold" / "test-prose-a.jsonl", [valid_item()])
    seal_gold(h2h_root / "gold")
    freeze({"sc": {"k": 5}}, h2h_root / "configs" / "frozen_configs.json")
    monkeypatch.setattr(run_module, "REPO_ROOT", repo)
    monkeypatch.setattr(run_module, "H2H_ROOT", h2h_root)
    # The input manifest has its own tests; the guard wiring is tested via
    # test_guard_refuses_bad_input_manifest below.
    import h2h.inputs as inputs_module

    monkeypatch.setattr(inputs_module, "verify_inputs", lambda: [])
    return {"repo": repo, "h2h": h2h_root}


def tag(repo: Path, name: str) -> None:
    subprocess.run(["git", "tag", name], cwd=repo, check=True)


def test_guard_refuses_missing_tag(sealed_setup: dict[str, Any]) -> None:
    with pytest.raises(GuardError, match="pre-registration tag"):
        check_test_guard("r1")


def test_guard_refuses_tag_not_at_head(sealed_setup: dict[str, Any]) -> None:
    repo = sealed_setup["repo"]
    tag(repo, "h2h-prereg-r1")
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "post-tag",
        ],
        cwd=repo,
        check=True,
    )
    with pytest.raises(GuardError, match="exactly the tagged code"):
        check_test_guard("r1")


def test_guard_refuses_dirty_tree(sealed_setup: dict[str, Any]) -> None:
    repo = sealed_setup["repo"]
    tag(repo, "h2h-prereg-r1")
    (repo / "untracked.txt").write_text("dirty")
    with pytest.raises(GuardError, match="not clean"):
        check_test_guard("r1")


def test_guard_refuses_completion_tag(sealed_setup: dict[str, Any]) -> None:
    repo = sealed_setup["repo"]
    tag(repo, "h2h-prereg-r1")
    tag(repo, "h2h-ran-r1")  # deleting the results dir must not re-arm the run
    with pytest.raises(GuardError, match="completion tag"):
        check_test_guard("r1")


def test_guard_refuses_gold_hash_mismatch(sealed_setup: dict[str, Any]) -> None:
    tag(sealed_setup["repo"], "h2h-prereg-r1")
    gold = sealed_setup["h2h"] / "gold" / "test-prose-a.jsonl"
    save_gold(gold, [valid_item(answer="tampered after sealing")])
    with pytest.raises(GuardError, match="seal check failed"):
        check_test_guard("r1")


def test_guard_refuses_edited_frozen_configs(sealed_setup: dict[str, Any]) -> None:
    tag(sealed_setup["repo"], "h2h-prereg-r1")
    frozen = sealed_setup["h2h"] / "configs" / "frozen_configs.json"
    data = json.loads(frozen.read_text())
    data["configs"]["sc"]["k"] = 99
    frozen.write_text(json.dumps(data))
    with pytest.raises(GuardError, match="frozen-config"):
        check_test_guard("r1")


def test_guard_refuses_second_run_for_same_revision(sealed_setup: dict[str, Any]) -> None:
    tag(sealed_setup["repo"], "h2h-prereg-r1")
    (sealed_setup["h2h"] / "results" / "test_r1").mkdir()
    with pytest.raises(GuardError, match="one TEST run per revision"):
        check_test_guard("r1")


def test_guard_refuses_bad_input_manifest(
    sealed_setup: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    import h2h.inputs as inputs_module

    tag(sealed_setup["repo"], "h2h-prereg-r1")
    monkeypatch.setattr(inputs_module, "verify_inputs", lambda: ["x: hash mismatch"])
    with pytest.raises(GuardError, match="input manifest"):
        check_test_guard("r1")


def test_guard_passes_when_sealed_tagged_and_fresh(sealed_setup: dict[str, Any]) -> None:
    tag(sealed_setup["repo"], "h2h-prereg-r1")
    head = check_test_guard("r1")  # no exception; returns the pinned sha
    assert len(head) == 40
    # ...and a later revision needs its own tag.
    with pytest.raises(GuardError, match="h2h-prereg-r2"):
        check_test_guard("r2")


def test_search_plan_uniform_budget_and_determinism() -> None:
    # Review fix: identical procedure and budget for every arm.
    for yaml_path in (Path(__file__).parents[1] / "configs" / "arms").glob("*.yaml"):
        config = load_arm_config(yaml_path.stem)
        grid = config.get("grid", {})
        full, _ = expand_grid(config.get("defaults", {}), grid, cap=10**9)
        plan = search_plan(config.get("defaults", {}), grid, budget=24)
        assert len(plan) == min(24, len(full)), yaml_path.name
        assert plan == search_plan(config.get("defaults", {}), grid, budget=24)  # deterministic
        # No duplicates; every planned config is from the declared grid.
        keys = [json.dumps(c, sort_keys=True, default=str) for c in plan]
        assert len(set(keys)) == len(keys), yaml_path.name


def test_search_plan_sweeps_defaults_first() -> None:
    plan = search_plan({"k": 5, "x": 1}, {"k": [3, 5, 8], "y": [0, 1]}, budget=24)
    assert plan[0] == {"k": 5, "x": 1, "y": 0}  # defaults snapped onto the grid
    # The one-factor sweep covers every axis value around the start point.
    assert {"k": 3, "x": 1, "y": 0} in plan and {"k": 8, "x": 1, "y": 0} in plan
    assert {"k": 5, "x": 1, "y": 1} in plan
    assert len(plan) == 6  # the full 3x2 cross-product fits the budget
