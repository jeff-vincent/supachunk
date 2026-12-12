"""E5 runner tests: fake LLMs, crafted contexts -> judge_results + C5 flow."""

from __future__ import annotations

import json
from pathlib import Path

from h2h.claims import assemble_claims
from h2h.e5 import run_e5, summarize_e5
from h2h.gold import Evidence, GoldItem
from h2h.llm import CachedLLM
from h2h.report import evaluate_claims


def gold_items() -> dict[str, GoldItem]:
    out = {}
    for i in range(12):
        stratum = "straddle" if i % 2 else "single"
        item = GoldItem(
            id=f"q{i}",
            corpus="test-prose-a",
            doc_id=f"doc{i // 2}",
            query=f"What is value number {i}?",
            answer=f"{i * 10} units",
            evidence=[Evidence(f"doc{i // 2}", f"the value is {i * 10} units")],
            strata=[stratum],
            split="test",
            reviewed=True,
        )
        out[item.id] = item
    return out


def write_contexts(run_dir: Path, arms: list[str]) -> None:
    group = run_dir / "test-prose-a"
    group.mkdir(parents=True)
    rows = []
    for arm in arms:
        for i in range(12):
            # sc contexts always contain the value; naive only on even queries.
            has = arm == "sc" or i % 2 == 0
            context = f"the value is {i * 10} units" if has else "irrelevant text"
            rows.append({"query_id": f"q{i}", "arm": arm, "budget": 800, "context": context})
    (group / "contexts.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )


def fake_llm(tmp_path: Path, name: str) -> CachedLLM:
    def call(model: str, prompt: str) -> str:
        if "GOLD ANSWER:" in prompt:  # judge: correct iff candidate echoes the gold
            gold = prompt.split("GOLD ANSWER:")[1].splitlines()[0].strip()
            candidate = prompt.split("CANDIDATE ANSWER:")[1].splitlines()[0].strip()
            verdict = "correct" if gold in candidate else "incorrect"
            return json.dumps({"verdict": verdict, "reason": "echo check"})
        # generator: answer from context or 'not found'
        context = prompt.split("CONTEXT:")[1].split("QUESTION:")[0]
        if "value is" in context:
            value = context.split("value is")[1].split("units")[0].strip()
            return f"{value} units"
        return "not found"

    return CachedLLM(call, cache_path=tmp_path / f"{name}.sqlite")


def test_run_e5_writes_results_and_c5_flows_into_claims(tmp_path: Path) -> None:
    run_dir = tmp_path / "test_r1"
    write_contexts(run_dir, ["sc", "naive", "li-automerge"])
    results = run_e5(
        run_dir,
        gold_items(),
        fake_llm(tmp_path, "gen"),
        fake_llm(tmp_path, "judge"),
        None,  # no cross-vendor in the offline test
        prose_labels=("test-prose-a",),
        pdf_labels=(),
        audit_n=10,
    )
    assert results["accuracy"]["sc"] == 1.0
    assert results["accuracy"]["naive"] == 0.5
    assert results["accuracy"]["no-context"] == 0.0  # contamination control
    assert results["audit_ok"] is None  # human audit pending
    assert results["best_prose_competitor"] in ("naive", "li-automerge")
    assert results["tokens_per_correct_lower"] is not None
    assert (run_dir / "judge_results.json").exists()
    assert (run_dir / "judgements.jsonl").exists()
    assert (run_dir / "audit_sample.json").exists()

    # The serialized results rehydrate into C5 and evaluate as PENDING.
    loaded = json.loads((run_dir / "judge_results.json").read_text())
    inputs, _ = assemble_claims([], [], judge_results=loaded)
    claims = evaluate_claims(inputs)
    assert claims["C5"].holds is None
    assert "PENDING" in claims["C5"].wording


def test_summarize_e5_weighted_comparison_prefers_best_competitor() -> None:
    judgements = []
    for i in range(12):
        stratum = "straddle" if i % 2 else "single"
        for arm, correct in (("sc", True), ("naive", i % 2 == 0), ("li-automerge", i % 3 == 0)):
            judgements.append(
                {
                    "query_id": f"q{i}",
                    "group": "test-prose-a",
                    "arm": arm,
                    "doc_id": f"doc{i // 2}",
                    "strata": [stratum],
                    "correct": correct,
                    "judged_by": "m",
                    "context_tokens": 100,
                }
            )
    results = summarize_e5(judgements, prose_labels=("test-prose-a",))
    assert results["best_prose_competitor"] == "naive"  # wins all singles
    comparison = results["accuracy_comparison"]
    assert comparison is not None and comparison.ci.point > 0  # sc wins straddles too
