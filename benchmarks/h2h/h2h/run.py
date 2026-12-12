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
from importlib.metadata import PackageNotFoundError, version  # noqa: E402
from pathlib import Path  # noqa: E402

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


def check_test_guard(revision: str) -> None:
    """``run.py test`` preconditions, all mechanical:

    1. the pre-registration tag ``h2h-prereg-<revision>`` exists,
    2. gold hashes match ``gold/SEALED.json`` (hashes checked, never read),
    3. frozen configs are intact,
    4. no results for this revision exist yet (one run per revision).
    """
    from h2h.gold import verify_sealed
    from h2h.tune import verify_frozen

    tag = f"h2h-prereg-{revision}"
    listed = subprocess.run(
        ["git", "tag", "-l", tag], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()
    if listed != tag:
        raise GuardError(f"missing pre-registration tag {tag!r}: freeze (P3) before testing")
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


def cmd_test(revision: str) -> int:
    check_test_guard(revision)
    print(f"guard passed for revision {revision}; experiment runner lands with T9/T11")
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
    args = parser.parse_args(argv)
    if args.command == "env":
        return cmd_env()
    if args.command == "prefetch-tiktoken":
        return cmd_prefetch_tiktoken()
    if args.command == "financebench-dryrun":
        return cmd_financebench_dryrun(args.repo, args.max_docs)
    if args.command == "test":
        return cmd_test(args.revision)
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
