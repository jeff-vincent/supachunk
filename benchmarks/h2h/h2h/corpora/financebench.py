"""FinanceBench loader and audit (test-pdf-public; addendum A2).

Facts baked in from the prep audit, verified against the pinned commit:

- Evidence entries use ``doc_name``, ``evidence_page_num``, ``evidence_text``
  (NOT the README's ``evidence_doc_name``); the question id is the string
  ``financebench_id``.
- ``evidence_page_num`` is already **zero-indexed** (verified 189/189).
- Strict containment is not usable as the primary metric here (plain
  extraction reproduces gold strictly for only ~65%/53% of items under
  PyMuPDF/pypdf); M2 soft coverage at 0.8 is primary, M1 reported beside it.
- License is unclear (reportedly CC BY-NC 4.0): fetch by script
  (``prep/scripts/fetch_financebench.py``), never redistribute the PDFs.

The dry run (T2 acceptance) reports question and PDF counts plus the share
of gold evidence found in each parser's text for its evidence page.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from h2h.corpora import bench_module

QUESTIONS_FILE = "data/financebench_open_source.jsonl"
PDF_DIR = "pdfs"
SOFT_COVERAGE_THRESHOLD = 0.8

_ALNUM = re.compile(r"[0-9A-Za-z]+")


@dataclass(frozen=True)
class FinanceBenchEvidence:
    doc_name: str
    page: int  # zero-indexed, as shipped
    text: str


@dataclass(frozen=True)
class FinanceBenchQuestion:
    financebench_id: str
    question: str
    answer: str
    question_type: str
    evidence: tuple[FinanceBenchEvidence, ...]


def load_questions(repo: Path) -> list[FinanceBenchQuestion]:
    path = repo / QUESTIONS_FILE
    questions: list[FinanceBenchQuestion] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        evidence = tuple(
            FinanceBenchEvidence(
                doc_name=e["doc_name"],
                page=int(e["evidence_page_num"]),
                text=e["evidence_text"],
            )
            for e in raw["evidence"]
        )
        questions.append(
            FinanceBenchQuestion(
                financebench_id=str(raw["financebench_id"]),
                question=raw["question"],
                answer=str(raw["answer"]),
                question_type=raw.get("question_type", ""),
                evidence=evidence,
            )
        )
    return questions


def referenced_pdfs(questions: list[FinanceBenchQuestion]) -> list[str]:
    return sorted({e.doc_name for q in questions for e in q.evidence})


def to_gold(questions: list[FinanceBenchQuestion]) -> list[dict[str, Any]]:
    """Map into the SPEC 4.1 gold schema (corpus ``test-pdf-public``)."""
    return [
        {
            "id": q.financebench_id,
            "corpus": "test-pdf-public",
            "doc_id": q.evidence[0].doc_name,
            "query": q.question,
            "answer": q.answer,
            "evidence": [
                {"doc_id": e.doc_name, "text": e.text, "page": e.page} for e in q.evidence
            ],
            "any_of": False,
            "strata": [],  # assigned by the T3 strata tagger
            "distractor_values": [],
            "split": "test",
            "author": "financebench",
            "reviewed": True,  # externally curated gold
        }
        for q in questions
    ]


def alnum_tokens(text: str) -> list[str]:
    return [t.lower() for t in _ALNUM.findall(text)]


def soft_coverage(evidence_text: str, context_text: str) -> float:
    """Share of the evidence's alphanumeric tokens present in the context (M2 basis).

    Multiset containment: repeated evidence tokens need matching multiplicity.
    """
    needed = Counter(alnum_tokens(evidence_text))
    if not needed:
        return 1.0
    have = Counter(alnum_tokens(context_text))
    missing = sum((needed - have).values())
    return 1.0 - missing / sum(needed.values())


def _pymupdf_pages(path: Path) -> list[str]:
    import pymupdf

    with pymupdf.open(path) as doc:  # type: ignore[no-untyped-call]  # pymupdf is partially typed
        return [str(page.get_text()) for page in doc]


def dry_run(repo: Path, *, max_docs: int | None = None) -> dict[str, Any]:
    """T2 acceptance report: counts and per-parser evidence reproducibility.

    For every evidence item whose PDF is present, extract its evidence page
    with pypdf and PyMuPDF and report the share found strictly (folded
    substring, ``scoring.fold``) and softly (token coverage >= 0.8).
    """
    from h2h.corpora.pdf import pypdf_pages

    fold = bench_module("scoring").fold
    questions = load_questions(repo)
    doc_names = referenced_pdfs(questions)
    pdf_dir = repo / PDF_DIR
    present = [n for n in doc_names if (pdf_dir / f"{n}.pdf").exists()]
    if max_docs is not None:
        present = present[:max_docs]
    present_set = set(present)

    pages_by_parser: dict[str, dict[str, list[str]]] = {"pypdf": {}, "pymupdf": {}}
    unreadable: dict[str, list[str]] = {"pypdf": [], "pymupdf": []}
    for name in present:
        path = pdf_dir / f"{name}.pdf"
        for parser, extract in (("pypdf", pypdf_pages), ("pymupdf", _pymupdf_pages)):
            try:
                pages_by_parser[parser][name] = extract(path)
            except Exception as exc:  # a parser that cannot read a filing is a result
                unreadable[parser].append(f"{name}: {type(exc).__name__}: {exc}")
                pages_by_parser[parser][name] = []

    totals = 0
    strict: Counter[str] = Counter()
    soft: Counter[str] = Counter()
    out_of_range = 0
    for q in questions:
        for e in q.evidence:
            if e.doc_name not in present_set:
                continue
            totals += 1
            for parser, pages in pages_by_parser.items():
                doc_pages = pages[e.doc_name]
                if e.page >= len(doc_pages):
                    out_of_range += 1
                    continue
                page_text = doc_pages[e.page]
                if fold(e.text) in fold(page_text):
                    strict[parser] += 1
                if soft_coverage(e.text, page_text) >= SOFT_COVERAGE_THRESHOLD:
                    soft[parser] += 1

    return {
        "questions": len(questions),
        "evidence_items": sum(len(q.evidence) for q in questions),
        "referenced_pdfs": len(doc_names),
        "pdfs_present": len(present),
        "evidence_items_scored": totals,
        "evidence_pages_out_of_range": out_of_range,
        "unreadable_docs": unreadable,
        "strict_containment_share": {
            parser: (strict[parser] / totals if totals else 0.0) for parser in pages_by_parser
        },
        f"soft_coverage_{SOFT_COVERAGE_THRESHOLD}_share": {
            parser: (soft[parser] / totals if totals else 0.0) for parser in pages_by_parser
        },
    }
