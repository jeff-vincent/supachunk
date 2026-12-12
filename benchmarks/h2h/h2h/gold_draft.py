"""Draft gold items from prep candidate files (SPEC 4.3.1; A7).

Consumes ``prep/data/gold_candidates_*.jsonl`` (verbatim evidence sentences
with context and strata hints), has the LLM propose a question and short
answer per candidate, validates each draft immediately (verbatim evidence,
6-gram leakage, answer length) and recomputes strata with real token counts.
The agent does not author gold itself; every draft goes to Jeff in
``gold_review.py`` and test items are invalid until ``reviewed: true``.

Usage::

    python -m h2h.gold_draft prep/data/gold_candidates_test-prose-a.jsonl \
        gold/test-prose-a.draft.jsonl --corpus-root /path/to/normalized/docs
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

H2H_ROOT = Path(__file__).resolve().parent.parent
if str(H2H_ROOT) not in sys.path:
    sys.path.insert(0, str(H2H_ROOT))

from h2h.gold import Evidence, GoldItem, validate_item  # noqa: E402  (script-mode path setup)
from h2h.llm import DEFAULT_DRAFT_MODEL, CachedLLM  # noqa: E402
from h2h.strata import tag_strata  # noqa: E402

PROMPT_TEMPLATE = (H2H_ROOT / "prompts" / "gold_draft.md").read_text(encoding="utf-8")


def build_prompt(candidate: Mapping[str, Any]) -> str:
    prompt = PROMPT_TEMPLATE
    for key, value in (
        ("doc_id", candidate["doc_id"]),
        ("context_prev", candidate.get("context_prev", "")),
        ("evidence", candidate["evidence"]),
        ("context_next", candidate.get("context_next", "")),
    ):
        prompt = prompt.replace("{" + key + "}", str(value))
    return prompt


def parse_draft_response(completion: str) -> tuple[str, str]:
    """Extract {"query", "answer"} from the completion; raises on anything else."""
    text = completion.strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in completion: {text[:120]!r}")
    parsed = json.loads(text[start : end + 1])
    return str(parsed["query"]), str(parsed["answer"])


REPAIR_SUFFIX = (
    "\n\nYour previous draft was rejected: {reason}\n"
    "Write a new question and answer fixing this. Paraphrase — never reuse "
    "6 consecutive words of the EVIDENCE — and keep the answer under 25 words.\n"
    'Reply with exactly one JSON object: {{"query": "...", "answer": "..."}}'
)


def draft_items(
    candidates: list[dict[str, Any]],
    llm: CachedLLM,
    model_id: str,
    doc_texts: Mapping[str, str],
    *,
    split: str = "test",
    max_repairs: int = 1,
    page_texts: Mapping[str, list[str]] | None = None,
) -> tuple[list[GoldItem], list[dict[str, Any]]]:
    """Draft one item per candidate; returns (drafts, rejects-with-reasons).

    A draft failing validation on *query/answer* grounds (6-gram leakage,
    answer length) gets ``max_repairs`` retries with the violation named.
    Evidence-level failures (not verbatim in the source) are not repairable
    by rephrasing and reject immediately.

    ``page_texts`` switches to the PDF page-anchored validation
    (``pdf_candidates.validate_pdf_evidence``): straddle evidence validates
    as a page-p prefix plus page-p+1 suffix, and strata come from the
    candidate (page anchors, not text offsets, carry the position).
    """
    drafts: list[GoldItem] = []
    rejects: list[dict[str, Any]] = []
    for candidate in candidates:
        base_prompt = build_prompt(candidate)
        prompt = base_prompt
        item: GoldItem | None = None
        errors: list[str] = []
        for _attempt in range(1 + max_repairs):
            completion = llm.complete("draft", model_id, prompt)
            try:
                query, answer = parse_draft_response(completion)
            except (ValueError, KeyError, json.JSONDecodeError) as exc:
                errors = [f"unparseable: {exc}"]
                prompt = base_prompt + REPAIR_SUFFIX.format(reason="reply was not a JSON object")
                continue
            item = _build_item(candidate, query, answer, doc_texts, split, page_texts)
            errors = _validate(item, candidate, doc_texts, page_texts)
            if not errors:
                break
            if any("not found verbatim" in e or "unknown doc_id" in e for e in errors):
                break  # not repairable by rephrasing
            prompt = base_prompt + REPAIR_SUFFIX.format(reason="; ".join(errors))
        if item is not None and not errors:
            drafts.append(item)
        else:
            rejects.append({"candidate": candidate["id"], "reason": "; ".join(errors)})
    return drafts, rejects


def _validate(
    item: GoldItem,
    candidate: Mapping[str, Any],
    doc_texts: Mapping[str, str],
    page_texts: Mapping[str, list[str]] | None,
) -> list[str]:
    if page_texts is None:
        return validate_item(item, doc_texts)
    from h2h.pdf_candidates import validate_pdf_evidence

    # Query/answer rules still apply; evidence location uses page anchors.
    surrogate_docs = {item.doc_id: item.evidence[0].text}  # satisfies the verbatim check
    errors = validate_item(item, surrogate_docs)
    pages = page_texts.get(item.doc_id)
    if pages is None:
        errors.append(f"evidence[0]: unknown doc_id {item.doc_id!r} (no page texts)")
    else:
        errors.extend(
            validate_pdf_evidence(item.evidence[0].text, candidate.get("pages", []), pages)
        )
    return errors


def _build_item(
    candidate: Mapping[str, Any],
    query: str,
    answer: str,
    doc_texts: Mapping[str, str],
    split: str,
    page_texts: Mapping[str, list[str]] | None = None,
) -> GoldItem:
    evidence_text = candidate["evidence"]
    pages = candidate.get("pages")
    if page_texts is not None:
        # PDF mode: page anchors carry the position; candidate strata stand.
        strata = list(candidate.get("strata", []))
        if candidate.get("distractor_value_hints") and "distractor" not in strata:
            strata.append("distractor")
    else:
        strata = tag_strata(
            evidence_text,
            doc_texts.get(candidate["doc_id"], ""),
            evidence_pages=pages,
            distractor_values=candidate.get("distractor_value_hints", []),
        )
    return GoldItem(
        id=f"{candidate['corpus']}-{candidate['id']}",
        corpus=candidate["corpus"],
        doc_id=candidate["doc_id"],
        query=query,
        answer=answer,
        evidence=[
            Evidence(
                doc_id=candidate["doc_id"],
                text=evidence_text,
                page=pages[0] if pages else None,
            )
        ],
        strata=strata,
        distractor_values=list(candidate.get("distractor_value_hints", [])),
        split=split,
        author="llm+human",
        reviewed=False,
    )


def _load_candidates(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def _load_corpus_texts(root: Path) -> dict[str, str]:
    """doc_id -> text from a normalized-corpus JSONL ({"doc_id", "text"} per
    line, as written by prep_prose.py) or a directory of files."""
    if root.is_file():
        texts = {}
        for line in root.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                texts[row["doc_id"]] = row["text"]
        return texts
    return {
        p.relative_to(root).with_suffix("").as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="h2h.gold_draft", description=__doc__)
    parser.add_argument("candidates", help="prep gold_candidates_*.jsonl")
    parser.add_argument("output", help="draft gold jsonl (reviewed: false)")
    parser.add_argument("--corpus-root", default=None, help="normalized corpus (jsonl or dir)")
    parser.add_argument(
        "--pdf-pages",
        default=None,
        help="page_texts.jsonl (h2h.pdf_candidates): page-anchored PDF validation",
    )
    parser.add_argument("--model", default=DEFAULT_DRAFT_MODEL)
    parser.add_argument("--split", default="test", choices=["dev", "test", "reserve"])
    parser.add_argument("--limit", type=int, default=None, help="draft only the first N")
    args = parser.parse_args(argv)
    if (args.corpus_root is None) == (args.pdf_pages is None):
        parser.error("exactly one of --corpus-root or --pdf-pages is required")

    from h2h.gold import save_gold
    from h2h.llm import anthropic_call

    candidates = _load_candidates(Path(args.candidates))[: args.limit]
    page_texts = None
    doc_texts: dict[str, str] = {}
    if args.pdf_pages is not None:
        from h2h.pdf_candidates import load_page_texts

        page_texts = load_page_texts(Path(args.pdf_pages))
    else:
        doc_texts = _load_corpus_texts(Path(args.corpus_root))
    llm = CachedLLM(anthropic_call(), cache_path=H2H_ROOT / "results" / "llm_cache.sqlite")
    drafts, rejects = draft_items(
        candidates, llm, args.model, doc_texts, split=args.split, page_texts=page_texts
    )
    save_gold(Path(args.output), drafts)
    rejects_path = Path(args.output).with_suffix(".rejects.json")
    rejects_path.write_text(json.dumps(rejects, indent=2) + "\n", encoding="utf-8")
    print(
        f"{len(drafts)} drafts -> {args.output}  ({len(rejects)} rejected -> {rejects_path});"
        f" llm calls {llm.calls_made}, cache hits {llm.cache_hits}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
