"""Human review of drafted gold (SPEC 4.3.2): Jeff accepts, edits or rejects
every test item. Resumable: decisions persist per item id in a sidecar file,
and a re-run picks up where the last session stopped.

Usage::

    python -m h2h.gold_review gold/test-prose-a.draft.jsonl gold/test-prose-a.jsonl

Commands at the prompt: [a]ccept  [e]dit (query/answer)  [r]eject  [s]kip  [q]uit.
Accepted items are written with ``reviewed: true``; only they reach the output.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, TextIO

H2H_ROOT = Path(__file__).resolve().parent.parent
if str(H2H_ROOT) not in sys.path:
    sys.path.insert(0, str(H2H_ROOT))

from h2h.gold import GoldItem, load_gold, save_gold  # noqa: E402  (script-mode path setup)


def _load_decisions(path: Path) -> dict[str, dict[str, Any]]:
    decisions: dict[str, dict[str, Any]] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                decisions[row["id"]] = row
    return decisions


def _append_decision(path: Path, decision: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(decision, ensure_ascii=False) + "\n")


def _show(item: GoldItem, out: TextIO) -> None:
    out.write(f"\n--- {item.id}  [{', '.join(item.strata) or 'no strata'}]\n")
    out.write(f"doc:      {item.doc_id}\n")
    out.write(f"query:    {item.query}\n")
    out.write(f"answer:   {item.answer}\n")
    for n, e in enumerate(item.evidence):
        page = f" (p.{e.page})" if e.page is not None else ""
        out.write(f"evidence[{n}]{page}: {e.text}\n")


def review(
    drafts: list[GoldItem],
    decisions_path: Path,
    *,
    stdin: TextIO,
    stdout: TextIO,
) -> list[GoldItem]:
    """Interactive pass over ``drafts``; returns every accepted item so far."""
    decisions = _load_decisions(decisions_path)
    pending = [d for d in drafts if d.id not in decisions]
    stdout.write(f"{len(drafts)} drafts, {len(decisions)} already decided, {len(pending)} to go\n")

    for item in pending:
        _show(item, stdout)
        while True:
            stdout.write("[a]ccept / [e]dit / [r]eject / [s]kip / [q]uit > ")
            stdout.flush()
            command = stdin.readline()
            if not command:  # EOF ends the session like quit
                command = "q"
            command = command.strip().lower() or "s"
            if command == "q":
                return _accepted(drafts, _load_decisions(decisions_path))
            if command == "s":
                break
            if command == "r":
                _append_decision(decisions_path, {"id": item.id, "action": "reject"})
                break
            if command == "e":
                stdout.write(f"query  [{item.query}]: ")
                stdout.flush()
                new_query = stdin.readline().strip()
                stdout.write(f"answer [{item.answer}]: ")
                stdout.flush()
                new_answer = stdin.readline().strip()
                _append_decision(
                    decisions_path,
                    {
                        "id": item.id,
                        "action": "accept",
                        "query": new_query or item.query,
                        "answer": new_answer or item.answer,
                    },
                )
                break
            if command == "a":
                _append_decision(decisions_path, {"id": item.id, "action": "accept"})
                break
            stdout.write("unrecognized\n")
    return _accepted(drafts, _load_decisions(decisions_path))


def _accepted(drafts: list[GoldItem], decisions: dict[str, dict[str, Any]]) -> list[GoldItem]:
    accepted = []
    for item in drafts:
        decision = decisions.get(item.id)
        if decision is None or decision["action"] != "accept":
            continue
        item.query = decision.get("query") or item.query
        item.answer = decision.get("answer") or item.answer
        item.reviewed = True
        accepted.append(item)
    return accepted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="h2h.gold_review", description=__doc__)
    parser.add_argument("drafts", help="draft gold jsonl from h2h.gold_draft")
    parser.add_argument("output", help="reviewed gold jsonl (accepted items only)")
    args = parser.parse_args(argv)

    drafts_path = Path(args.drafts)
    decisions_path = drafts_path.with_suffix(".decisions.jsonl")
    accepted = review(load_gold(drafts_path), decisions_path, stdin=sys.stdin, stdout=sys.stdout)
    save_gold(Path(args.output), accepted)
    print(f"\n{len(accepted)} accepted -> {args.output} (decisions: {decisions_path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
