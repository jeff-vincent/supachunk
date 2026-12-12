"""T10 acceptance: generate/judge pipeline with a mocked LLM — caching makes
the second run free, 'not found' is judged by rule, plan counts only new
calls, the audit sample is blind, kappa matches hand computation, and the
spend meter aborts past the USD cap."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from h2h.judge import (
    JUDGE_MODEL,
    Judgement,
    cohens_kappa,
    cross_vendor_audit,
    generate_answer,
    judge_answer,
    plan_calls,
    sample_audit,
)
from h2h.llm import CachedLLM, LLMCallCapExceeded, SpendMeter


def scripted_llm(tmp_path: Path, replies: dict[str, str]) -> tuple[CachedLLM, list[str]]:
    calls: list[str] = []

    def fake(model: str, prompt: str) -> str:
        calls.append(prompt)
        for needle, reply in replies.items():
            if needle in prompt:
                return reply
        raise AssertionError(f"unscripted prompt: {prompt[:80]}")

    return CachedLLM(fake, cache_path=tmp_path / "cache.sqlite"), calls


def test_generate_then_judge_and_second_run_is_free(tmp_path: Path) -> None:
    llm, calls = scripted_llm(
        tmp_path,
        {
            # Most-specific needle first: the judge prompt also contains the question.
            "CANDIDATE ANSWER: 41 newton meters": json.dumps(
                {"verdict": "correct", "reason": "matches gold"}
            ),
            "QUESTION: What is the torque?": "41 newton meters",
        },
    )
    answer = generate_answer(llm, "The torque is 41 N·m.", "What is the torque?")
    verdict = judge_answer(llm, "What is the torque?", "41 N·m", answer)
    assert answer == "41 newton meters"
    assert verdict.correct is True and verdict.judged_by == JUDGE_MODEL
    first_run_calls = len(calls)
    # Second run: identical prompts, zero new model calls.
    answer2 = generate_answer(llm, "The torque is 41 N·m.", "What is the torque?")
    verdict2 = judge_answer(llm, "What is the torque?", "41 N·m", answer2)
    assert (answer2, verdict2.correct) == (answer, True)
    assert len(calls) == first_run_calls


def test_not_found_is_incorrect_without_a_judge_call(tmp_path: Path) -> None:
    llm, calls = scripted_llm(tmp_path, {})
    verdict = judge_answer(llm, "q", "gold", "not found")
    assert verdict == Judgement(False, "generator replied 'not found'", "rule")
    assert verdict.correct is False and calls == []
    assert judge_answer(llm, "q", "gold", "Not found.").judged_by == "rule"


def test_unparseable_judge_reply_retries_then_scores_incorrect(tmp_path: Path) -> None:
    replies = iter(["I think it's fine!", "still not json"])
    calls: list[str] = []

    def flaky(model: str, prompt: str) -> str:
        calls.append(prompt)
        return next(replies)

    llm = CachedLLM(flaky, cache_path=tmp_path / "c.sqlite")
    verdict = judge_answer(llm, "q", "gold", "some answer")
    assert verdict.correct is False and verdict.judged_by == "unparseable"
    assert len(calls) == 2  # one retry with the format restated
    assert "not a single JSON object" in calls[1]


def test_unparseable_then_valid_retry_recovers(tmp_path: Path) -> None:
    replies = iter(["garbage", json.dumps({"verdict": "correct", "reason": "ok"})])
    llm = CachedLLM(lambda m, p: next(replies), cache_path=tmp_path / "c2.sqlite")
    verdict = judge_answer(llm, "q", "gold", "some answer")
    assert verdict.correct is True and verdict.judged_by == JUDGE_MODEL


def test_plan_counts_only_uncached_calls(tmp_path: Path) -> None:
    llm, _ = scripted_llm(tmp_path, {"warm": "ok"})
    llm.complete("generate", "m", "warm prompt")
    pending = [
        ("generate", "m", "warm prompt"),
        ("generate", "m", "cold prompt"),
        ("judge", "m", "warm prompt"),  # different role: separate cache key
    ]
    assert plan_calls(llm, pending) == 2


def test_audit_sample_is_blind_and_deterministic() -> None:
    judgements = [
        {
            "query_id": f"q{i}",
            "arm": "sc" if i % 2 else "naive",
            "question": f"question {i}",
            "gold_answer": "g",
            "candidate": "c",
            "correct": bool(i % 3),
        }
        for i in range(300)
    ]
    sample = sample_audit(judgements, n=100, seed=7)
    assert len(sample) == 100
    assert sample == sample_audit(judgements, n=100, seed=7)  # deterministic
    assert all("arm" not in row for row in sample)  # blind to arm
    assert {row["audit_id"] for row in sample} == set(range(100))


def test_cohens_kappa_known_answers() -> None:
    assert cohens_kappa([True, False, True, False], [True, False, True, False]) == 1.0
    # Hand-computed: agree 0.5, judge P(T)=0.5, human P(T)=0.5 -> pe=0.5, kappa=0.
    assert cohens_kappa([True, True, False, False], [True, False, True, False]) == pytest.approx(
        0.0
    )
    with pytest.raises(ValueError):
        cohens_kappa([True], [True, False])


def test_cross_vendor_audit_rejudges_blind_sample(tmp_path: Path) -> None:
    # The cross-vendor judge disagrees on one of four rows; 'not found' is
    # still judged by rule without a call.
    audit_rows = [
        {
            "audit_id": 0,
            "question": "q0",
            "gold_answer": "g",
            "candidate": "right answer",
            "judge_correct": True,
        },
        {
            "audit_id": 1,
            "question": "q1",
            "gold_answer": "g",
            "candidate": "wrong answer",
            "judge_correct": False,
        },
        {
            "audit_id": 2,
            "question": "q2",
            "gold_answer": "g",
            "candidate": "disputed answer",
            "judge_correct": True,
        },
        {
            "audit_id": 3,
            "question": "q3",
            "gold_answer": "g",
            "candidate": "not found",
            "judge_correct": False,
        },
    ]

    def cross(model: str, prompt: str) -> str:
        assert model == "cross-model"
        verdict = "incorrect" if "disputed" in prompt or "wrong" in prompt else "correct"
        return json.dumps({"verdict": verdict, "reason": "x"})

    calls: list[str] = []

    def counting(model: str, prompt: str) -> str:
        calls.append(prompt)
        return cross(model, prompt)

    report = cross_vendor_audit(
        CachedLLM(counting, cache_path=tmp_path / "x.sqlite"), audit_rows, model="cross-model"
    )
    assert report["n"] == 4 and len(calls) == 3  # 'not found' spent no call
    assert report["agreement"] == pytest.approx(0.75)  # one disagreement (audit_id 2)
    assert report["unparseable"] == 0
    assert report["verdicts"][2] == {
        "audit_id": 2,
        "cross_correct": False,
        "primary_correct": True,
        "judged_by": "cross-model",
        "reason": "x",
    }


def test_usd_spend_cap_aborts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("H2H_MAX_LLM_USD", "0.001")
    meter = SpendMeter(usd_per_mtok_in=1.0, usd_per_mtok_out=5.0)

    def fake(model: str, prompt: str) -> str:
        meter.add(500, 100)  # $0.001 per call at these prices
        return "ok"

    llm = CachedLLM(fake, cache_path=tmp_path / "c.sqlite", meter=meter)
    llm.complete("generate", "m", "p1")
    assert meter.usd == pytest.approx(0.001)
    with pytest.raises(LLMCallCapExceeded, match="USD"):
        llm.complete("generate", "m", "p2")
    assert llm.complete("generate", "m", "p1") == "ok"  # cache stays free
