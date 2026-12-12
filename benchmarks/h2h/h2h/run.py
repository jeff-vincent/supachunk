"""Harness entry point.

T0 subcommands::

    python -m h2h.run env                # write results/env.json (pinned + installed versions)
    python -m h2h.run prefetch-tiktoken  # cache the cl100k_base BPE file for offline use

Later tasks add ``plan``, ``test`` (with the P4 seal guard) and tuning.
Run from ``benchmarks/h2h/`` or anywhere; paths resolve relative to this file.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import tomllib

H2H_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = H2H_ROOT.parent.parent
TIKTOKEN_CACHE = H2H_ROOT / ".tiktoken_cache"

# Allow running as a plain script (python benchmarks/h2h/h2h/run.py ...).
if str(H2H_ROOT) not in sys.path:
    sys.path.insert(0, str(H2H_ROOT))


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
    args = parser.parse_args(argv)
    if args.command == "env":
        return cmd_env()
    if args.command == "prefetch-tiktoken":
        return cmd_prefetch_tiktoken()
    if args.command == "financebench-dryrun":
        return cmd_financebench_dryrun(args.repo, args.max_docs)
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
