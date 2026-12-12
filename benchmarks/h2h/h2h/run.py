"""Harness entry point.

T0 subcommands::

    python -m h2h.run env                # write results/env.json (pinned + installed versions)
    python -m h2h.run prefetch-tiktoken  # cache the cl100k_base BPE file for offline use

Later tasks add ``plan``, ``test`` (with the P4 seal guard) and tuning.
Run from ``benchmarks/h2h/`` or anywhere; paths resolve relative to this file.
"""

from __future__ import annotations

# Script-mode guard, before any other import: running this file directly puts
# the package directory at sys.path[0], where types.py shadows the stdlib
# module on interpreters that have not cached it yet (CI 3.12: enum imports
# types mid-startup). Replace it with the package parent so `import h2h.*`
# works instead.
import os  # noqa: E402
import sys  # noqa: E402

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != _PKG_DIR]
_H2H_DIR = os.path.dirname(_PKG_DIR)
if _H2H_DIR not in sys.path:
    sys.path.insert(0, _H2H_DIR)

import argparse  # noqa: E402
import json  # noqa: E402
import platform  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402
from importlib.metadata import PackageNotFoundError, version  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import tomllib  # noqa: E402

H2H_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = H2H_ROOT.parent.parent
TIKTOKEN_CACHE = H2H_ROOT / ".tiktoken_cache"


def pinned_packages() -> dict[str, str]:
    """The exact pins of the ``h2h`` dependency group in pyproject.toml."""
    with (REPO_ROOT / "pyproject.toml").open("rb") as f:
        pyproject = tomllib.load(f)
    pins: dict[str, str] = {}
    for req in pyproject["dependency-groups"]["h2h"]:
        if isinstance(req, str) and "==" in req:
            name, _, pin = req.partition("==")
            pins[name.strip()] = pin.strip()
    return pins


def installed_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def collect_env() -> dict[str, object]:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    pinned = pinned_packages()
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "git_commit": commit or None,
        "pinned": pinned,
        "installed": {name: installed_version(name) for name in pinned},
    }


def cmd_env() -> int:
    env = collect_env()
    out = H2H_ROOT / "results" / "env.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(env, indent=2) + "\n")
    pinned = pinned_packages()
    mismatches = {
        name: (pin, installed_version(name))
        for name, pin in pinned.items()
        if installed_version(name) != pin
    }
    print(f"wrote {out}")
    if mismatches:
        print(f"PIN MISMATCHES: {mismatches}", file=sys.stderr)
        return 1
    return 0


def cmd_prefetch_tiktoken() -> int:
    """Cache cl100k_base into TIKTOKEN_CACHE (A3: first use needs the network)."""
    TIKTOKEN_CACHE.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(TIKTOKEN_CACHE))
    import tiktoken

    enc = tiktoken.get_encoding("cl100k_base")
    n = len(enc.encode("supachunk h2h harness"))
    cached = sorted(p.name for p in TIKTOKEN_CACHE.iterdir())
    print(f"cl100k_base ready ({n} tokens for probe); cache: {cached}")
    return 0


class GuardError(RuntimeError):
    """A P4 precondition failed; the TEST run must not proceed (SPEC 7)."""


def _git(args: list[str]) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def check_test_guard(revision: str) -> str:
    """``run.py test`` preconditions, all mechanical (review-hardened):

    1. the pre-registration tag ``h2h-prereg-<revision>`` exists AND points at
       HEAD, with a clean working tree — the tag pins the exact code that runs,
    2. gold hashes match ``gold/SEALED.json`` (hashes checked, never read),
    3. frozen configs are intact,
    4. the completion tag ``h2h-ran-<revision>`` does not exist and no results
       directory exists — one run per revision; the completion tag survives a
       deleted (gitignored) results directory, so re-arming the run requires a
       visible, deliberate ``git tag -d``.

    Returns the HEAD sha, recorded in the results.
    """
    from h2h.gold import verify_sealed
    from h2h.tune import verify_frozen

    tag = f"h2h-prereg-{revision}"
    if _git(["tag", "-l", tag]) != tag:
        raise GuardError(f"missing pre-registration tag {tag!r}: freeze (P3) before testing")
    head = _git(["rev-parse", "HEAD"])
    tag_commit = _git(["rev-parse", f"{tag}^{{commit}}"])
    if head != tag_commit:
        raise GuardError(
            f"tag {tag} points at {tag_commit[:12]}, HEAD is {head[:12]}: "
            "the sealed run must execute exactly the tagged code"
        )
    if _git(["status", "--porcelain"]):
        raise GuardError("working tree is not clean: commit or stash before the sealed run")
    done_tag = f"h2h-ran-{revision}"
    if _git(["tag", "-l", done_tag]) == done_tag:
        raise GuardError(
            f"completion tag {done_tag} exists: one TEST run per revision; a bug fix "
            "starts the next revision with a new tag and the RESERVE split"
        )
    problems = verify_sealed(H2H_ROOT / "gold")
    if problems:
        raise GuardError("gold seal check failed: " + "; ".join(problems))
    problems = verify_frozen(H2H_ROOT / "configs" / "frozen_configs.json")
    if problems:
        raise GuardError("frozen-config check failed: " + "; ".join(problems))
    results_dir = H2H_ROOT / "results" / f"test_{revision}"
    if results_dir.exists():
        raise GuardError(
            f"{results_dir} already exists: one TEST run per revision; a bug fix "
            "starts the next revision with a new tag and the RESERVE split"
        )
    from h2h.inputs import verify_inputs

    problems = verify_inputs()
    if problems:
        raise GuardError("TEST-input manifest check failed: " + "; ".join(problems))
    return head


def _test_groups() -> list[Any]:
    """The sealed TEST corpus groups (built only at P4)."""
    from h2h.corpora.financebench import load_questions, to_gold
    from h2h.corpora.pdf import load_pdf_corpus
    from h2h.gold import GoldItem, load_gold
    from h2h.test_run import CorpusGroup, prose_group_from_normalized

    data = REPO_ROOT / "benchmarks" / "data"
    prose_budgets = [120, 240, 480, 800, 1600]
    groups = [
        prose_group_from_normalized(
            "test-prose-a",
            data / "prose_prep" / "normalized_docs_test-prose-a.jsonl",
            H2H_ROOT / "gold" / "test-prose-a.jsonl",
            prose_budgets,
        ),
        prose_group_from_normalized(
            "test-prose-b",
            data / "prose_prep" / "normalized_docs_test-prose-b.jsonl",
            H2H_ROOT / "gold" / "test-prose-b.jsonl",
            prose_budgets,
        ),
    ]
    inhouse_gold = [
        g for g in load_gold(H2H_ROOT / "gold" / "test-pdf-inhouse.jsonl") if g.reviewed
    ]
    groups.append(
        CorpusGroup(
            corpora=[load_pdf_corpus("test-pdf-inhouse", data / "pdf_inhouse" / "selected")],
            gold=inhouse_gold,
            budgets=[240, 800],
            label="test-pdf-inhouse",
        )
    )
    fb_questions = load_questions(data / "financebench")
    fb_gold = [GoldItem.from_json(g) for g in to_gold(fb_questions)]
    from h2h.corpora.financebench import referenced_pdfs

    groups.append(
        CorpusGroup(
            corpora=[
                load_pdf_corpus(
                    "test-pdf-public",
                    data / "financebench" / "pdfs",
                    # Only the 84 referenced filings: the directory also holds
                    # the unreferenced in-house source docs (review item 4).
                    doc_ids=referenced_pdfs(fb_questions),
                )
            ],
            gold=fb_gold,
            budgets=[800, 1600, 3200],  # A2: tight budgets cannot hold the evidence
            label="test-pdf-public",
        )
    )
    return groups


def _claims_and_report(out: Path, revision: str) -> str:
    """Assemble ClaimInputs from the run's records, evaluate C1-C5, decide the
    verdict and write the report — one mechanical pass (review r1.2 item 1)."""
    from h2h.claims import assemble_claims
    from h2h.report import decide_verdict, evaluate_claims, render_report
    from h2h.test_run import _load_records

    def records_for(labels: list[str]) -> list[Any]:
        rows: list[Any] = []
        for label in labels:
            path = out / label / "records.jsonl"
            if path.exists():
                rows.extend(_load_records(path))
        return rows

    prose = records_for(["test-prose-a", "test-prose-b", "dev-fastapi"])
    pdf = records_for(["test-pdf-inhouse"])
    judge_path = out / "judge_results.json"
    judge_results = json.loads(judge_path.read_text()) if judge_path.exists() else None
    inputs, detail = assemble_claims(prose, pdf, judge_results=judge_results)
    claims = evaluate_claims(inputs)
    verdict = decide_verdict(claims, inputs)
    sections = [
        ("Claim detail", json.dumps(detail.tables, indent=2, default=str)),
        ("Notes", "\n".join(f"- {n}" for n in detail.notes) or "(none)"),
    ]
    report = render_report(revision=revision, claims=claims, verdict=verdict, sections=sections)
    (out / f"REPORT_{revision}.md").write_text(report, encoding="utf-8")
    return verdict


def cmd_test(revision: str, dev: bool) -> int:
    from h2h.arms import ARMS
    from h2h.embed import CachedEmbedder, sentence_transformer_encode
    from h2h.test_run import dev_group, run_groups

    embedder = CachedEmbedder(
        "MongoDB/voyage-4-nano",
        sentence_transformer_encode("MongoDB/voyage-4-nano"),
        cache_path=H2H_ROOT / "results" / "embed_cache.sqlite",
    )
    if dev:
        # Same orchestration path, DEV inputs, no guard, overwritable output.
        groups = [dev_group(8, 10, [240, 800])]
        arm_params: dict[str, dict[str, Any]] = {arm_id: {} for arm_id in ARMS}
        out = H2H_ROOT / "results" / "test_dev_dryrun"
        results = run_groups(groups, embedder, arm_params, out)
        print(json.dumps(results["groups"]["dev-fastapi"]["comparisons@800"], indent=2))
        verdict = _claims_and_report(out, "dev-dryrun")
        print(f"dev dry run through the TEST path -> {out} (verdict wiring: {verdict})")
        return 0

    head = check_test_guard(revision)
    frozen = json.loads((H2H_ROOT / "configs" / "frozen_configs.json").read_text())
    arm_params = frozen["configs"]
    out = H2H_ROOT / "results" / f"test_{revision}"
    run_groups(_test_groups(), embedder, arm_params, out)
    verdict = _claims_and_report(out, revision)
    (out / "RUN.json").write_text(
        json.dumps(
            {"revision": revision, "git_sha": head, "frozen_sha": frozen["sha256"]}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "tag", f"h2h-ran-{revision}"], cwd=REPO_ROOT, check=True)
    print(
        f"TEST run {revision} complete at {head[:12]} -> {out} "
        f"(verdict {verdict}; completion tag h2h-ran-{revision})"
    )
    return 0


def cmd_dev_dry_run(num_docs: int | None, num_queries: int | None, budgets: list[int]) -> int:
    """T13: end-to-end DEV dry run at small n — every arm through the full
    runner — recording runtime and the E5 LLM-call plan before any spend."""
    from h2h.arms import ARMS
    from h2h.corpora import PreparedCorpusData, PreparedDoc, bench_module
    from h2h.embed import CachedEmbedder, sentence_transformer_encode
    from h2h.experiments import RunConfig, run_flows
    from h2h.gold import Evidence, GoldItem

    real = bench_module("real_corpus")
    bench_docs, bench_queries = real.load_real_corpus()
    real_dir = REPO_ROOT / "benchmarks" / "data" / "real"
    if num_docs is not None:
        bench_docs = bench_docs[:num_docs]
    doc_ids = {d.doc_id for d in bench_docs}
    queries = [q for q in bench_queries if q.doc_id in doc_ids]
    if num_queries is not None:
        queries = queries[:num_queries]
    corpus = PreparedCorpusData(
        "dev-fastapi",
        tuple(
            PreparedDoc(
                doc_id=d.doc_id,
                raw_text="\n".join(d.raw_pages),
                items=tuple(d.items),
                raw_pages=tuple(d.raw_pages),
                source_path=real_dir / f"{d.doc_id}.md",
            )
            for d in bench_docs
        ),
    )
    gold = [
        GoldItem(
            id=f"dev-{i}",
            corpus="dev-fastapi",
            doc_id=q.doc_id,
            query=q.text,
            answer="",
            evidence=[Evidence(doc_id=q.doc_id, text=p) for p in q.required_phrases],
            split="dev",
            reviewed=True,
        )
        for i, q in enumerate(queries)
    ]
    embedder = CachedEmbedder(
        "MongoDB/voyage-4-nano",
        sentence_transformer_encode("MongoDB/voyage-4-nano"),
        cache_path=H2H_ROOT / "results" / "embed_cache.sqlite",
    )
    config = RunConfig(arms={arm_id: {} for arm_id in ARMS}, budgets=budgets, label="dev-dry-run")
    started = time.monotonic()
    summary = run_flows([corpus], gold, embedder, config, H2H_ROOT / "results" / "dev_dryrun")
    elapsed = time.monotonic() - started

    print(f"\ndev dry run: {len(corpus)} docs, {len(gold)} queries, budgets {budgets}")
    for arm_id, by_budget in summary["arms"].items():
        cells = "  ".join(
            f"@{b} {v['containment']:.0%} ({v['mean_tokens']:.0f}tok, {v['overflows']}ovf)"
            for b, v in by_budget.items()
        )
        print(f"  {arm_id:>14s}  {cells}")
    print(f"  runtime {elapsed:.0f}s (embed cache: {H2H_ROOT / 'results' / 'embed_cache.sqlite'})")

    contexts = len(summary["arms"]) * len(budgets) * len(gold)
    print("\nE5 plan (before any LLM spend — review this):")
    print(
        f"  generate calls <= {contexts} (arms x budgets x queries; cache-aware plan at run time)"
    )
    print(f"  judge calls    <= {contexts} ('not found' judged by rule, so typically fewer)")
    print("  full TEST-scale estimate: arms x budgets x ~390 test queries")
    print("  caps: H2H_MAX_LLM_CALLS / H2H_MAX_LLM_USD (prices via H2H_USD_PER_MTOK_IN/_OUT)")
    return 0


def cmd_e5(revision: str) -> int:
    """E5 accuracy gate as a second pass over the sealed run's own contexts;
    appends judge artifacts and re-renders the report with C5 (amendment
    r1.3 — containment records are untouched)."""
    import os

    from h2h.corpora.financebench import load_questions, to_gold
    from h2h.e5 import run_e5
    from h2h.gold import GoldItem, load_gold
    from h2h.judge import plan_calls
    from h2h.llm import CachedLLM, SpendMeter, anthropic_call, openai_call

    out = H2H_ROOT / "results" / f"test_{revision}"
    if not out.exists():
        print(f"no results at {out}: run `test --revision {revision}` first")
        return 1
    gold: dict[str, GoldItem] = {}
    for name in ("test-prose-a", "test-prose-b", "test-pdf-inhouse"):
        for item in load_gold(H2H_ROOT / "gold" / f"{name}.jsonl"):
            gold[item.id] = item
    for raw in to_gold(load_questions(REPO_ROOT / "benchmarks" / "data" / "financebench")):
        item = GoldItem.from_json(raw)
        gold[item.id] = item

    cache = H2H_ROOT / "results" / "llm_cache.sqlite"
    meter = SpendMeter()
    llm_generate = CachedLLM(anthropic_call(max_tokens=200, meter=meter), cache, meter=meter)
    llm_judge = CachedLLM(anthropic_call(max_tokens=300, meter=meter), cache, meter=meter)
    llm_cross = (
        CachedLLM(openai_call(max_tokens=300), cache) if os.environ.get("OPENAI_API_KEY") else None
    )
    _ = plan_calls  # the cache-aware plan: every call below is cached/capped
    results = run_e5(out, gold, llm_generate, llm_judge, llm_cross)
    print(json.dumps({k: v for k, v in results.items() if k != "accuracy"}, indent=2, default=str))
    print("accuracy:", json.dumps(results["accuracy"], indent=2))
    verdict = _claims_and_report(out, revision)
    print(f"report re-rendered with C5 -> {out}/REPORT_{revision}.md (verdict {verdict})")
    print(f"LLM spend: {meter.input_tokens} in / {meter.output_tokens} out tokens")
    return 0


def _bench_gold(path: Path, corpus_id: str) -> list[Any]:
    """BenchQuery-format jsonl (query/doc_id/required_phrases) -> GoldItems."""
    from h2h.gold import Evidence, GoldItem

    items: list[Any] = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        row = json.loads(line)
        items.append(
            GoldItem(
                id=f"{corpus_id}-{i}",
                corpus=corpus_id,
                doc_id=row["doc_id"],
                query=row["query"],
                answer="",
                evidence=[Evidence(doc_id=row["doc_id"], text=p) for p in row["required_phrases"]],
                strata=["single"],
                split="dev",
                reviewed=True,
            )
        )
    return items


def cmd_tune(arms: list[str] | None) -> int:
    """P2: uniform search (min(24, |grid|) evaluations, identical procedure)
    per arm on the three DEV corpora; freeze the winners (SPEC 3.3, amendment
    r1.1 item 5 / r1.2 item 5: same budget for every arm, with the best-so-far
    trajectory, grid coverage and a still-rising flag in the tuning report)."""
    import time

    from h2h.arms import ARMS
    from h2h.corpora.markdown import load_markdown_corpus
    from h2h.corpora.pdf import load_pdf_corpus
    from h2h.embed import CachedEmbedder, sentence_transformer_encode
    from h2h.test_run import dev_group
    from h2h.tune import freeze, tune_arm

    bench = REPO_ROOT / "benchmarks"
    fastapi = dev_group(None, None, [800])
    corpora = [
        fastapi.corpora[0],
        load_markdown_corpus("dev-starlette", bench / "data" / "holdout"),
        load_pdf_corpus("dev-pdf", bench / "data" / "pdf"),
    ]
    gold_by_corpus = {
        "dev-fastapi": fastapi.gold,
        "dev-starlette": _bench_gold(bench / "holdout_gold.jsonl", "dev-starlette"),
        "dev-pdf": _bench_gold(bench / "pdf_gold.jsonl", "dev-pdf"),
    }
    n_gold = sum(len(v) for v in gold_by_corpus.values())
    embedder = CachedEmbedder(
        "MongoDB/voyage-4-nano",
        sentence_transformer_encode("MongoDB/voyage-4-nano"),
        cache_path=H2H_ROOT / "results" / "embed_cache.sqlite",
    )
    arm_ids = arms if arms else list(ARMS)
    unknown = [a for a in arm_ids if a not in ARMS]
    if unknown:
        print(f"unknown arms: {unknown}")
        return 1
    selected: dict[str, dict[str, Any]] = {}
    reports: list[dict[str, Any]] = []
    print(f"tuning {len(arm_ids)} arms on {n_gold} DEV queries", flush=True)
    for arm_id in arm_ids:
        start = time.time()
        report = tune_arm(arm_id, corpora, gold_by_corpus, embedder)
        report["seconds"] = round(time.time() - start, 1)
        selected[arm_id] = report["best"]["params"]
        reports.append(report)
        print(
            f"{arm_id}: containment {report['best']['containment']:.3f} "
            f"({report['evaluations']}/{report['grid_size']} configs, "
            f"still_rising={report['still_rising']}, {report['seconds']}s)",
            flush=True,
        )
    digest = freeze(selected)
    out = H2H_ROOT / "results" / "tune_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"arms": reports}, indent=2, sort_keys=True) + "\n")
    print(f"frozen_configs.json sha256={digest}; trajectories -> {out}")
    return 0


def cmd_financebench_dryrun(repo: str, max_docs: int | None) -> int:
    """T2 acceptance: counts + per-parser evidence reproducibility report."""
    from h2h.corpora.financebench import dry_run

    report = dry_run(Path(repo), max_docs=max_docs)
    out = H2H_ROOT / "results" / "financebench_dryrun.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="h2h.run")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("env", help="write results/env.json and verify pins")
    sub.add_parser("prefetch-tiktoken", help="cache the cl100k_base encoding for offline runs")
    fb = sub.add_parser(
        "financebench-dryrun",
        help="report question/PDF counts and per-parser evidence reproducibility",
    )
    fb.add_argument("repo", help="FinanceBench checkout (prep/scripts/fetch_financebench.py)")
    fb.add_argument("--max-docs", type=int, default=None, help="limit PDFs scanned (smoke runs)")
    test = sub.add_parser("test", help="run the sealed TEST phase (P4; guarded)")
    test.add_argument("--revision", default="r1")
    test.add_argument(
        "--dev", action="store_true", help="dry-run the TEST orchestration on DEV (no guard)"
    )
    dry = sub.add_parser("dev-dry-run", help="small-n end-to-end run on DEV + E5 call plan (T13)")
    dry.add_argument("--docs", type=int, default=8)
    dry.add_argument("--queries", type=int, default=10)
    dry.add_argument("--budgets", type=int, nargs="+", default=[240, 800])
    sub.add_parser(
        "freeze-inputs",
        help="hash every gitignored TEST input into configs/inputs_manifest.json (P3)",
    )
    e5 = sub.add_parser("e5", help="E5 accuracy gate over the sealed run's contexts")
    e5.add_argument("--revision", default="r1")
    tune = sub.add_parser("tune", help="P2: uniform per-arm search on DEV; freeze winners")
    tune.add_argument("--arms", nargs="+", default=None, help="subset of arms (default: all)")
    args = parser.parse_args(argv)
    if args.command == "env":
        return cmd_env()
    if args.command == "prefetch-tiktoken":
        return cmd_prefetch_tiktoken()
    if args.command == "financebench-dryrun":
        return cmd_financebench_dryrun(args.repo, args.max_docs)
    if args.command == "test":
        return cmd_test(args.revision, args.dev)
    if args.command == "dev-dry-run":
        return cmd_dev_dry_run(args.docs, args.queries, args.budgets)
    if args.command == "freeze-inputs":
        from h2h.inputs import freeze_inputs

        path = freeze_inputs()
        print(f"wrote {path} — commit it before tagging")
        return 0
    if args.command == "e5":
        return cmd_e5(args.revision)
    if args.command == "tune":
        return cmd_tune(args.arms)
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
