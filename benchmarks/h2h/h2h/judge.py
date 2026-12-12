"""Answer generation and judging (SPEC section 9; T10).

One fixed generator and one judge for every arm. The judge sees only the
question, the gold answer and the generated answer — never the context.
"not found" replies are incorrect by rule, decided in code without spending
a judge call. All calls go through the exact-prompt cache, so a repeat run
makes zero new calls; ``plan`` prints the number of calls a run would make
before any spending.

Models (user decision 2026-12-11: Anthropic, lightweight): generator
``H2H_GENERATOR_MODEL`` (default ``claude-haiku-5-5``), judge
``H2H_JUDGE_MODEL`` (default ``claude-sonnet-5-5`` — a stronger, *newer*
model than the generator, per review; the SPEC asked for a different
*vendor* family, recorded as a deviation since both are Anthropic by
decision; a cross-vendor judge on the 100-pair audit sample is the
recorded mitigation and needs a second provider's key).

Unparseable judge replies are retried once with the format restated; a
still-unparseable reply scores incorrect with ``judged_by="unparseable"``
so the runner can report the rate instead of silently absorbing it.
"""

from __future__ import annotations

import json
import os
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from h2h.llm import CachedLLM

H2H_ROOT = Path(__file__).resolve().parent.parent
GENERATOR_MODEL = os.environ.get("H2H_GENERATOR_MODEL", "claude-haiku-5-5")
JUDGE_MODEL = os.environ.get("H2H_JUDGE_MODEL", "claude-sonnet-5-5")
#: Cross-vendor audit judge (SPEC amendment 5): re-judges the audit sample to
#: bound same-family bias. Pinned OpenAI snapshot, verified via the models API.
AUDIT_JUDGE_MODEL = os.environ.get("H2H_AUDIT_JUDGE_MODEL", "gpt-5.4-mini-2026-03-17")
NOT_FOUND = "not found"


def _template(name: str) -> str:
    return (H2H_ROOT / "prompts" / name).read_text(encoding="utf-8")


def _fill(template: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace("{" + key + "}", value)
    return template


def generate_answer(
    llm: CachedLLM, context: str, question: str, *, model: str = GENERATOR_MODEL
) -> str:
    prompt = _fill(_template("generate.md"), {"context": context, "question": question})
    return llm.complete("generate", model, prompt).strip()


@dataclass(frozen=True)
class Judgement:
    correct: bool
    reason: str
    judged_by: str  # "rule" (code) or the judge model id


def judge_answer(
    llm: CachedLLM,
    question: str,
    gold_answer: str,
    candidate: str,
    *,
    model: str = JUDGE_MODEL,
) -> Judgement:
    if candidate.strip().lower().rstrip(".") == NOT_FOUND:
        return Judgement(correct=False, reason="generator replied 'not found'", judged_by="rule")
    prompt = _fill(
        _template("judge.md"),
        {"question": question, "gold_answer": gold_answer, "candidate": candidate},
    )
    for attempt in (0, 1):
        completion = llm.complete("judge", model, prompt)
        parsed = _parse_judgement(completion)
        if parsed is not None:
            verdict, reason = parsed
            return Judgement(correct=verdict == "correct", reason=reason, judged_by=model)
        if attempt == 0:  # one retry with the format restated (review fix)
            prompt += (
                "\n\nYour previous reply was not a single JSON object. Reply with exactly:"
                ' {"verdict": "correct" or "incorrect", "reason": "one short line"}'
            )
    return Judgement(
        correct=False,
        reason=f"unparseable judge reply after retry: {completion.strip()[:80]}",
        judged_by="unparseable",
    )


def _parse_judgement(completion: str) -> tuple[str, str] | None:
    text = completion.strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    verdict = str(parsed.get("verdict", "")).lower()
    if verdict not in ("correct", "incorrect"):
        return None
    return verdict, str(parsed.get("reason", ""))


def plan_calls(
    llm: CachedLLM,
    pending: Sequence[tuple[str, str, str]],
) -> int:
    """Number of *new* LLM calls a run would make: ``pending`` holds
    (role, model_id, prompt) triples; cached ones are free (SPEC 9)."""
    import hashlib

    new = 0
    for role, model_id, prompt in pending:
        sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        row = llm._db.execute(
            "SELECT 1 FROM llm_cache WHERE role = ? AND model_id = ? AND prompt_sha = ?",
            (role, model_id, sha),
        ).fetchone()
        if row is None:
            new += 1
    return new


def generation_plan(
    items: Sequence[Any], contexts_by_arm: dict[str, dict[str, str]]
) -> list[tuple[str, str, str]]:
    """(role, model, prompt) triples for a full generate pass (judge calls
    cannot be planned exactly before generation; they are at most as many)."""
    template = _template("generate.md")
    pending = []
    for contexts in contexts_by_arm.values():
        for item in items:
            context = contexts.get(item.id)
            if context is None:
                continue
            prompt = _fill(template, {"context": context, "question": item.query})
            pending.append(("generate", GENERATOR_MODEL, prompt))
    return pending


# --- human audit (SPEC 9): 100 sampled pairs, blind to arm; Cohen's kappa ---


def sample_audit(
    judgements: Sequence[dict[str, Any]], *, n: int = 100, seed: int = 7
) -> list[dict[str, Any]]:
    """Blind audit sample: (id, question, gold, candidate, judge verdict) with
    the arm withheld; deterministic order for a resumable review."""
    rng = random.Random(seed)
    sample = rng.sample(list(judgements), min(n, len(judgements)))
    return [
        {
            "audit_id": i,
            "query_id": j["query_id"],
            "question": j["question"],
            "gold_answer": j["gold_answer"],
            "candidate": j["candidate"],
            "judge_correct": j["correct"],
        }
        for i, j in enumerate(sample)
    ]


def cohens_kappa(judge: Sequence[bool], human: Sequence[bool]) -> float:
    """Binary Cohen's kappa between the judge and the human audit labels."""
    if len(judge) != len(human) or not judge:
        raise ValueError("aligned non-empty label lists required")
    n = len(judge)
    agree = sum(1 for a, b in zip(judge, human, strict=True) if a == b) / n
    p_judge = sum(judge) / n
    p_human = sum(human) / n
    expected = p_judge * p_human + (1 - p_judge) * (1 - p_human)
    if expected == 1.0:
        return 1.0
    return (agree - expected) / (1 - expected)


def cross_vendor_audit(
    llm: CachedLLM,
    audit_rows: Sequence[dict[str, Any]],
    *,
    model: str = AUDIT_JUDGE_MODEL,
) -> dict[str, Any]:
    """Re-judge the blind audit sample with a second-vendor judge (SPEC
    amendment 5: all primary roles are Anthropic by owner decision, so a
    cross-vendor judge bounds same-family bias on the audit sample).

    ``llm`` must wrap a cross-vendor CallFn (``openai_call``); the judge
    prompt, the 'not found' rule and the unparseable handling are identical
    to the primary judge. Returns per-row verdicts, agreement and kappa
    against the primary judge's labels carried in the audit rows.
    """
    verdicts: list[dict[str, Any]] = []
    for row in audit_rows:
        judgement = judge_answer(
            llm, row["question"], row["gold_answer"], row["candidate"], model=model
        )
        verdicts.append(
            {
                "audit_id": row["audit_id"],
                "cross_correct": judgement.correct,
                "primary_correct": row["judge_correct"],
                "judged_by": judgement.judged_by,
                "reason": judgement.reason,
            }
        )
    primary = [bool(v["primary_correct"]) for v in verdicts]
    cross = [bool(v["cross_correct"]) for v in verdicts]
    agreement = sum(1 for a, b in zip(primary, cross, strict=True) if a == b) / len(verdicts)
    unparseable = sum(1 for v in verdicts if v["judged_by"] == "unparseable")
    return {
        "model": model,
        "n": len(verdicts),
        "agreement": agreement,
        "kappa_vs_primary": cohens_kappa(cross, primary),
        "unparseable": unparseable,
        "verdicts": verdicts,
    }
