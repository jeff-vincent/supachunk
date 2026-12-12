"""E5 answer-accuracy gate (SPEC section 9), run as a second mechanical pass
after the sealed containment run: it reads the run's own ``contexts.jsonl``
(the exact scored strings), generates with the fixed generator, judges with
the fixed judge, re-judges the blind audit sample with the cross-vendor
judge, and writes ``judge_results.json`` so ``_claims_and_report`` can
re-render the report with C5. No containment number changes.

Pre-registered scope (amendment r1.3): C5's accuracy comparison pools the
prose TEST corpora under the same post-stratified weights as C1; PDF accuracy
is reported descriptively. The human audit (100 blind pairs) stays pending
until the owner labels them; C5 is PENDING, not failed, until then.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from h2h.claims import PROSE_WEIGHTS
from h2h.gold import GoldItem
from h2h.judge import (
    AUDIT_JUDGE_MODEL,
    GENERATOR_MODEL,
    JUDGE_MODEL,
    cross_vendor_audit,
    generate_answer,
    judge_answer,
    sample_audit,
)
from h2h.llm import CachedLLM
from h2h.report import Comparison
from h2h.stats import stratum_weights_per_query, weighted_paired_bootstrap
from h2h.test_run import CLAIM_ARM, COMPETITOR_ARMS, position_stratum
from h2h.tokens import count_tokens

PRIMARY_BUDGET = 800
NO_CONTEXT_ARM = "no-context"


def load_contexts(run_dir: Path, labels: Sequence[str]) -> list[dict[str, Any]]:
    rows = []
    for label in labels:
        path = run_dir / label / "contexts.jsonl"
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                row["group"] = label
                rows.append(row)
    return rows


def run_e5(
    run_dir: Path,
    gold_by_id: Mapping[str, GoldItem],
    llm_generate: CachedLLM,
    llm_judge: CachedLLM,
    llm_cross: CachedLLM | None,
    *,
    prose_labels: Sequence[str] = ("test-prose-a", "test-prose-b"),
    pdf_labels: Sequence[str] = ("test-pdf-inhouse", "test-pdf-public"),
    audit_n: int = 100,
) -> dict[str, Any]:
    contexts = load_contexts(run_dir, [*prose_labels, *pdf_labels])
    at_800 = [c for c in contexts if c["budget"] == PRIMARY_BUDGET]

    judgements: list[dict[str, Any]] = []
    for row in at_800:
        item = gold_by_id.get(row["query_id"])
        if item is None:
            continue
        answer = generate_answer(llm_generate, row["context"], item.query)
        verdict = judge_answer(llm_judge, item.query, item.answer, answer)
        judgements.append(
            {
                "query_id": item.id,
                "group": row["group"],
                "arm": row["arm"],
                "doc_id": item.doc_id,
                "strata": list(item.strata),
                "question": item.query,
                "gold_answer": item.answer,
                "candidate": answer,
                "correct": verdict.correct,
                "judged_by": verdict.judged_by,
                "context_tokens": count_tokens(row["context"]),
            }
        )
    # The contamination control: the generator with no context at all.
    for item in {g["query_id"]: gold_by_id[g["query_id"]] for g in judgements}.values():
        answer = generate_answer(llm_generate, "(no context provided)", item.query)
        verdict = judge_answer(llm_judge, item.query, item.answer, answer)
        judgements.append(
            {
                "query_id": item.id,
                "group": "no-context",
                "arm": NO_CONTEXT_ARM,
                "doc_id": item.doc_id,
                "strata": list(item.strata),
                "question": item.query,
                "gold_answer": item.answer,
                "candidate": answer,
                "correct": verdict.correct,
                "judged_by": verdict.judged_by,
                "context_tokens": 0,
            }
        )

    results = summarize_e5(judgements, prose_labels=prose_labels)

    audit = sample_audit([j for j in judgements if j["arm"] != NO_CONTEXT_ARM], n=audit_n, seed=7)
    (run_dir / "audit_sample.json").write_text(
        json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if llm_cross is not None and audit:
        results["cross_vendor"] = cross_vendor_audit(llm_cross, audit, model=AUDIT_JUDGE_MODEL)
        results["cross_vendor"].pop("verdicts", None)
    results["audit_pending"] = True  # the human labels 100 pairs blind (SPEC 9)
    results["models"] = {
        "generator": GENERATOR_MODEL,
        "judge": JUDGE_MODEL,
        "cross_vendor": AUDIT_JUDGE_MODEL,
    }

    (run_dir / "judgements.jsonl").write_text(
        "".join(json.dumps(j, ensure_ascii=False) + "\n" for j in judgements), encoding="utf-8"
    )
    (run_dir / "judge_results.json").write_text(
        json.dumps(results, indent=2, default=_jsonable) + "\n", encoding="utf-8"
    )
    return results


def summarize_e5(
    judgements: Sequence[Mapping[str, Any]], *, prose_labels: Sequence[str]
) -> dict[str, Any]:
    """Accuracy per arm; the C5 comparison on prose under the C1 weights."""
    by_arm: dict[str, list[Mapping[str, Any]]] = {}
    for row in judgements:
        by_arm.setdefault(row["arm"], []).append(row)
    accuracy = {arm: sum(r["correct"] for r in rows) / len(rows) for arm, rows in by_arm.items()}
    tokens_per_correct = {}
    for arm, rows in by_arm.items():
        correct = sum(r["correct"] for r in rows)
        total_tokens = sum(r["context_tokens"] for r in rows)
        tokens_per_correct[arm] = total_tokens / correct if correct else None

    # C5 comparison: prose pool, post-stratified weights, vs best competitor.
    prose = [r for r in judgements if r["group"] in prose_labels]
    prose_by_arm: dict[str, dict[str, Mapping[str, Any]]] = {}
    for row in prose:
        prose_by_arm.setdefault(row["arm"], {})[row["query_id"]] = row

    def weighted_accuracy(rows: Mapping[str, Mapping[str, Any]]) -> float | None:
        if not rows:
            return None
        strata = [position_stratum(r["strata"]) for r in rows.values()]
        if set(PROSE_WEIGHTS) - set(strata):
            return None
        w = stratum_weights_per_query(strata, weights=PROSE_WEIGHTS)
        values = [float(r["correct"]) for r in rows.values()]
        return float(sum(wi * v for wi, v in zip(w, values, strict=True)) / sum(w))

    best_arm, best_value = None, None
    for arm in COMPETITOR_ARMS:
        value = weighted_accuracy(prose_by_arm.get(arm, {}))
        if value is not None and (best_value is None or value > best_value):
            best_arm, best_value = arm, value

    comparison = None
    tokens_lower = None
    if best_arm is not None and CLAIM_ARM in prose_by_arm:
        sc_rows = prose_by_arm[CLAIM_ARM]
        best_rows = prose_by_arm[best_arm]
        shared = sorted(set(sc_rows) & set(best_rows))
        if shared:
            strata = [position_stratum(sc_rows[q]["strata"]) for q in shared]
            if not (set(PROSE_WEIGHTS) - set(strata)):
                w = stratum_weights_per_query(strata, weights=PROSE_WEIGHTS)
                ci = weighted_paired_bootstrap(
                    [float(sc_rows[q]["correct"]) for q in shared],
                    [float(best_rows[q]["correct"]) for q in shared],
                    [sc_rows[q]["doc_id"] for q in shared],
                    list(w),
                )
                comparison = Comparison(
                    ci=ci, holm_p=ci.p_two_sided if ci.p_two_sided is not None else 1.0
                )
        sc_tpc = tokens_per_correct.get(CLAIM_ARM)
        best_tpc = tokens_per_correct.get(best_arm)
        if sc_tpc is not None and best_tpc is not None:
            tokens_lower = sc_tpc < best_tpc

    return {
        "accuracy": accuracy,
        "tokens_per_correct": tokens_per_correct,
        "best_prose_competitor": best_arm,
        "accuracy_comparison": comparison,
        "tokens_per_correct_lower": tokens_lower,
        "audit_ok": None,  # pending the human audit; C5 stays PENDING
        "n_judgements": len(judgements),
        "unparseable_rate": (
            sum(1 for j in judgements if j["judged_by"] == "unparseable") / len(judgements)
            if judgements
            else 0.0
        ),
    }


def _jsonable(value: Any) -> Any:
    from dataclasses import asdict, is_dataclass

    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"not JSON-serializable: {type(value)}")
