"""In-house PDF gold candidates and page-anchored validation (A5).

Cross-page straddle evidence can never be verbatim in raw page-joined text —
furniture interleaves at the page break by construction — so PDF drafting
validates **per part**: the evidence must reconstruct as a prefix found
(folded) on page ``p`` plus a suffix found on page ``p+1``; single-page
evidence must be folded-contained in its page. Page texts are pymupdf
extraction, the same source the candidates were built from.

Also generates single-page candidates so the in-house set is not
straddle-only (SPEC: n >= 60 with >= 15 straddle).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

H2H_ROOT = Path(__file__).resolve().parent.parent
if str(H2H_ROOT) not in sys.path:
    sys.path.insert(0, str(H2H_ROOT))

from h2h.corpora import bench_module  # noqa: E402

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_PAGE_NUMBER = re.compile(r"^\d{1,3}$")
_BOILERPLATE = re.compile(r"(Section|Article)\s+\d+\.\d+|hereinafter|herein\b")
_ANAPHORA = re.compile(r"^(This|It|These|Those|However|Also|But|And|So|Then|Thus)\b")


def _fold() -> Callable[[str], str]:
    fold: Callable[[str], str] = bench_module("scoring").fold
    return fold


def _page_prose(page_text: str) -> str:
    lines = []
    for raw in page_text.splitlines():
        line = raw.strip()
        if not line or _PAGE_NUMBER.fullmatch(line) or line.lower() in {"table of contents"}:
            continue
        lines.append(line)
    return " ".join(lines)


def single_page_candidates(
    doc_id: str,
    pages: Sequence[str],
    *,
    cap: int = 2,
    min_words: int = 14,
    max_words: int = 45,
    skip_leading_pages: int = 2,
) -> list[dict[str, Any]]:
    """Clean single-page evidence sentences, deterministic, at most ``cap``.

    Rules mirror the prose prep: sentence-terminated, bounded length, a
    specific marker (digit), no table residue, no exhibit boilerplate, no
    leading anaphora. Cover pages are skipped.
    """
    out: list[dict[str, Any]] = []
    for page_index in range(skip_leading_pages, len(pages)):
        if len(out) >= cap:
            break
        for sentence in _SENTENCE.split(_page_prose(pages[page_index])):
            sentence = sentence.strip()
            words = sentence.split()
            if not (min_words <= len(words) <= max_words):
                continue
            if not sentence.endswith((".", "!", "?")):
                continue
            if not any(ch.isdigit() for ch in sentence):
                continue
            if sum(ch.isdigit() for ch in sentence) / len(sentence) > 0.12:
                continue
            if _BOILERPLATE.search(sentence) or _ANAPHORA.match(sentence):
                continue
            out.append(
                {
                    "corpus": "test-pdf-inhouse",
                    "doc_id": doc_id,
                    "pages": [page_index],
                    "evidence": sentence,
                    "strata": ["single"],
                    "id": hashlib.sha1((doc_id + sentence).encode()).hexdigest()[:10],
                }
            )
            break  # one per page, spread across the document
    return out


_TERMINATOR = re.compile(r"[.!?]\s*$")


def cross_page_candidates(
    doc_id: str,
    pages: Sequence[str],
    *,
    cap: int = 3,
    exclude_ids: frozenset[str] | set[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Cross-page straddle candidates (same rules as the prep script): page p
    ends mid-sentence, page p+1 resumes lowercase; the sentence is assembled
    across the break and carries both zero-indexed pages. Used for the
    RESERVE split so a revision r2 can retest C3's straddle claim
    (review r1.2 item 6)."""
    out: list[dict[str, Any]] = []
    for page_index in range(len(pages) - 1):
        if len(out) >= cap:
            break
        a_lines = [ln for ln in (_page_prose_lines(pages[page_index]))]
        b_lines = [ln for ln in (_page_prose_lines(pages[page_index + 1]))]
        if not a_lines or not b_lines:
            continue
        if _TERMINATOR.search(a_lines[-1]):
            continue  # the page ends at a sentence boundary: no straddle
        if not b_lines[0][:1].islower():
            continue  # the next page starts a fresh sentence or heading
        tail: list[str] = []
        for line in reversed(a_lines):
            tail.insert(0, line)
            if _TERMINATOR.search(line) and len(tail) > 1:
                tail = tail[1:]
                break
            if len(tail) >= 8:
                break
        head: list[str] = []
        for line in b_lines:
            head.append(line)
            if _TERMINATOR.search(line):
                break
            if len(head) >= 8:
                break
        sentence = re.sub(r"\s+", " ", " ".join(tail + head)).strip()
        words = sentence.split()
        if not (14 <= len(words) <= 80) or not _TERMINATOR.search(sentence):
            continue
        if sum(ch.isdigit() for ch in sentence) / len(sentence) > 0.12:
            continue
        if _BOILERPLATE.search(sentence):
            continue
        candidate_id = hashlib.sha1((doc_id + sentence).encode()).hexdigest()[:10]
        if candidate_id in exclude_ids:
            continue
        out.append(
            {
                "corpus": "test-pdf-inhouse",
                "doc_id": doc_id,
                "pages": [page_index, page_index + 1],
                "evidence": sentence,
                "strata": ["straddle", "page-break"],
                "id": candidate_id,
            }
        )
    return out


def _page_prose_lines(page_text: str) -> list[str]:
    lines = []
    for raw in page_text.splitlines():
        line = raw.strip()
        if not line or _PAGE_NUMBER.fullmatch(line) or line.lower() in {"table of contents"}:
            continue
        lines.append(line)
    return lines


def validate_pdf_evidence(
    evidence_text: str, evidence_pages: Sequence[int], pages: Sequence[str]
) -> list[str]:
    """Page-anchored verbatim check (folded). Straddles must split into a
    page-``p`` prefix and a page-``p+1`` suffix at a word boundary."""
    fold = _fold()
    needle = fold(evidence_text)
    indices = sorted(set(evidence_pages))
    if any(p >= len(pages) or p < 0 for p in indices):
        return [f"evidence page out of range: {indices} of {len(pages)} pages"]
    if len(indices) == 1:
        if needle in fold(pages[indices[0]]):
            return []
        return [f"evidence not found verbatim (folded) on page {indices[0]}"]
    if len(indices) == 2 and indices[1] == indices[0] + 1:
        first = fold(pages[indices[0]])
        second = fold(pages[indices[1]])
        words = evidence_text.split()
        for split in range(1, len(words)):
            prefix = fold(" ".join(words[:split]))
            suffix = fold(" ".join(words[split:]))
            if prefix and suffix and prefix in first and suffix in second:
                return []
        return [
            f"straddle evidence not found verbatim (folded) as a page-{indices[0]} prefix "
            f"plus page-{indices[1]} suffix"
        ]
    return [f"unsupported evidence page span {indices} (single page or adjacent pair)"]


def load_page_texts(path: Path) -> dict[str, list[str]]:
    """{doc_id, pages: [...]} per line."""
    out: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["doc_id"]] = list(row["pages"])
    return out


def dump_page_texts(pdfs: Mapping[str, Path], out_path: Path) -> None:
    import pymupdf

    with out_path.open("w", encoding="utf-8") as f:
        for doc_id, pdf_path in sorted(pdfs.items()):
            with pymupdf.open(pdf_path) as doc:  # type: ignore[no-untyped-call]
                pages = [page.get_text() for page in doc]
            f.write(json.dumps({"doc_id": doc_id, "pages": pages}, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    """Generate single-page candidates + the page-texts file for validation.

    Usage: python -m h2h.pdf_candidates PDF_DIR OUT_DIR [cap_per_doc]
    (PDF_DIR may contain symlinks; doc_id = filename stem.)
    """
    import argparse

    parser = argparse.ArgumentParser(prog="h2h.pdf_candidates", description=main.__doc__)
    parser.add_argument("pdf_dir")
    parser.add_argument("out_dir")
    parser.add_argument("--cap", type=int, default=2)
    args = parser.parse_args(argv)
    pdf_dir, out_dir = Path(args.pdf_dir), Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pdfs = {p.stem: p for p in sorted(pdf_dir.glob("*.pdf"))}
    dump_page_texts(pdfs, out_dir / "page_texts.jsonl")
    page_texts = load_page_texts(out_dir / "page_texts.jsonl")
    candidates = []
    for doc_id, pages in sorted(page_texts.items()):
        candidates.extend(single_page_candidates(doc_id, pages, cap=args.cap))
    with (out_dir / "gold_candidates_single.jsonl").open("w", encoding="utf-8") as f:
        for c in candidates:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"{len(candidates)} single-page candidates from {len(page_texts)} docs -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
