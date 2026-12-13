"""The TEST-phase orchestration (P4) and its DEV dry run.

``run_groups`` is the single path for both: build arms from frozen (or
default) configs, run every corpus group at its budgets through
``experiments.run_flows``, then compute the pre-registered statistics —
document-clustered bootstrap CIs and exact McNemars for ``sc`` against every
competitor (Holm-adjusted across the family), post-stratified prose
containment at natural straddle prevalence, and budget-curve areas.

Pre-registered estimand notes (SPEC amendments, review items 1 and 5):
- Claims are evaluated for arm ``sc`` only; ``sc+expand``/``sc-sent`` are
  descriptive.
- The prose primary containment is post-stratified to the natural straddle
  prevalence measured on the full candidate pools (straddle 0.098), because
  the review-sampled gold over-weights straddles ~4x; the straddle stratum
  is also reported separately.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from h2h.corpora import PreparedCorpusData, PreparedDoc, bench_module
from h2h.experiments import QueryRecord, RunConfig, run_flows
from h2h.gold import GoldItem, load_gold
from h2h.stats import holm, mcnemar_exact, paired_bootstrap

H2H_ROOT = Path(__file__).resolve().parent.parent

CLAIM_ARM = "sc"
COMPETITOR_ARMS = ("naive", "li-window", "li-automerge", "lc-parent", "docling-hybrid")
#: Natural straddle prevalence from the full candidate pools (k8s 537/5634,
#: rust 412/4078 -> pooled 0.098); review-sampled gold carries ~44%.
NATURAL_STRADDLE_PREVALENCE = 0.098


@dataclass
class CorpusGroup:
    corpora: list[PreparedCorpusData]
    gold: list[GoldItem]
    budgets: list[int]
    label: str


def position_stratum(strata: Sequence[str]) -> str:
    return "straddle" if "straddle" in strata else "single"


def post_stratified_containment(
    records: Sequence[QueryRecord], *, straddle_weight: float = NATURAL_STRADDLE_PREVALENCE
) -> float | None:
    """Pooled containment re-weighted to natural stratum prevalence."""
    by_stratum: dict[str, list[bool]] = {"single": [], "straddle": []}
    for record in records:
        by_stratum[position_stratum(record.strata)].append(record.strict)
    if not by_stratum["single"] or not by_stratum["straddle"]:
        return None
    single = sum(by_stratum["single"]) / len(by_stratum["single"])
    straddle = sum(by_stratum["straddle"]) / len(by_stratum["straddle"])
    return (1 - straddle_weight) * single + straddle_weight * straddle


def comparisons_at_budget(
    records: Sequence[QueryRecord], budget: int, *, resamples: int = 10_000
) -> dict[str, Any]:
    """sc vs every competitor on strict containment at one budget: paired
    outcomes per query, doc-clustered bootstrap CI, exact McNemar, Holm."""
    by_arm: dict[str, dict[str, QueryRecord]] = {}
    for record in records:
        if record.budget == budget:
            by_arm.setdefault(record.arm, {})[record.query_id] = record
    if CLAIM_ARM not in by_arm:
        return {}
    sc_rows = by_arm[CLAIM_ARM]
    out: dict[str, Any] = {}
    pvalues: dict[str, float] = {}
    for arm in COMPETITOR_ARMS:
        rows = by_arm.get(arm)
        if not rows:
            continue
        shared = sorted(set(sc_rows) & set(rows))
        if not shared:
            continue
        a = [float(sc_rows[q].strict) for q in shared]
        b = [float(rows[q].strict) for q in shared]
        docs = [sc_rows[q].doc_id for q in shared]
        wins = sum(1 for q in shared if sc_rows[q].strict and not rows[q].strict)
        losses = sum(1 for q in shared if rows[q].strict and not sc_rows[q].strict)
        ci = paired_bootstrap(a, b, docs, resamples=resamples)
        p = mcnemar_exact(wins, losses)
        pvalues[arm] = p
        out[arm] = {
            "n": len(shared),
            "diff": ci.point,
            "ci": [ci.lo, ci.hi],
            "wins": wins,
            "losses": losses,
            "mcnemar_p": p,
        }
    adjusted = holm(pvalues) if pvalues else {}
    for arm, padj in adjusted.items():
        out[arm]["holm_p"] = padj
    return out


def run_groups(
    groups: Sequence[CorpusGroup],
    embedder: Any,
    arm_params: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    *,
    primary_budget: int = 800,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    git_sha = _git_sha()
    results: dict[str, Any] = {"git_sha": git_sha, "groups": {}}
    for group in groups:
        started = time.monotonic()
        config = RunConfig(arms=arm_params, budgets=group.budgets, label=group.label)
        group_dir = out_dir / group.label
        summary = run_flows(group.corpora, group.gold, embedder, config, group_dir)
        records = _load_records(group_dir / "records.jsonl")
        post = {
            arm: post_stratified_containment(
                [r for r in records if r.arm == arm and r.budget == primary_budget]
            )
            for arm in arm_params
        }
        results["groups"][group.label] = {
            "summary": summary,
            "post_stratified_containment@800": post,
            "comparisons@800": comparisons_at_budget(records, primary_budget),
            "seconds": time.monotonic() - started,
        }
    (out_dir / "stats.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results


def _load_records(path: Path) -> list[QueryRecord]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(QueryRecord(**json.loads(line)))
    return rows


def _git_sha() -> str:
    import subprocess

    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=H2H_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


# --- corpus-group builders ---


def prose_group_from_normalized(
    corpus_id: str, normalized_docs: Path, gold_file: Path, budgets: list[int]
) -> CorpusGroup:
    """TEST prose corpus: every arm ingests the *normalized* docs (shared
    corpus preparation; A=B for markdown and the gold evidence is verbatim in
    this text, unlike raw markdown with link/shortcode syntax).

    Each doc is also materialized to disk (derived from the hash-pinned
    normalized jsonl, idempotent) because docling-hybrid parses
    ``source_path`` itself — without a file it cannot join the prose pool
    (amendment 19)."""
    real_corpus = bench_module("real_corpus")
    materialized_root = normalized_docs.parent / "materialized" / corpus_id
    docs = []
    for line in normalized_docs.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        bench_doc = real_corpus.parse_markdown(row["doc_id"], row["text"])
        source_path = materialized_root / f"{row['doc_id']}.md"
        source_path.parent.mkdir(parents=True, exist_ok=True)
        # Write only on change: a rewrite would bump mtime and invalidate the
        # docling-hybrid .dldoc.json cache for no reason.
        if not source_path.exists() or source_path.read_text(encoding="utf-8") != row["text"]:
            source_path.write_text(row["text"], encoding="utf-8")
        docs.append(
            PreparedDoc(
                doc_id=row["doc_id"],
                raw_text=row["text"],
                items=tuple(bench_doc.items),
                source_path=source_path,
            )
        )
    gold = [g for g in load_gold(gold_file) if g.reviewed]
    return CorpusGroup(
        corpora=[PreparedCorpusData(corpus_id, tuple(docs))],
        gold=gold,
        budgets=budgets,
        label=corpus_id,
    )


def dev_group(num_docs: int | None, num_queries: int | None, budgets: list[int]) -> CorpusGroup:
    """The DEV dry-run group (dev-fastapi), through the same path as TEST."""
    from h2h.gold import Evidence

    real = bench_module("real_corpus")
    bench_docs, bench_queries = real.load_real_corpus()
    real_dir = H2H_ROOT.parent / "data" / "real"
    if num_docs is not None:
        bench_docs = bench_docs[:num_docs]
    doc_ids = {d.doc_id for d in bench_docs}
    queries = [q for q in bench_queries if q.doc_id in doc_ids][:num_queries]
    docs = tuple(
        PreparedDoc(
            doc_id=d.doc_id,
            raw_text="\n".join(d.raw_pages),
            items=tuple(d.items),
            raw_pages=tuple(d.raw_pages),
            source_path=real_dir / f"{d.doc_id}.md",
        )
        for d in bench_docs
    )
    gold = [
        GoldItem(
            id=f"dev-{i}",
            corpus="dev-fastapi",
            doc_id=q.doc_id,
            query=q.text,
            answer="",
            evidence=[Evidence(doc_id=q.doc_id, text=p) for p in q.required_phrases],
            strata=["single"],  # dev gold predates strata; position tags unknown
            split="dev",
            reviewed=True,
        )
        for i, q in enumerate(queries)
    ]
    return CorpusGroup(
        corpora=[PreparedCorpusData("dev-fastapi", docs)],
        gold=gold,
        budgets=budgets,
        label="dev-fastapi",
    )
