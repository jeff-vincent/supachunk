"""Tests for the PDF gold path: single-page candidates, page-anchored
validation (straddle split rule), and PDF-mode drafting."""

from __future__ import annotations

import json

from h2h.gold_draft import draft_items
from h2h.llm import CachedLLM
from h2h.pdf_candidates import single_page_candidates, validate_pdf_evidence

PAGE_2 = (
    "Operations overview begins here with context.\n"
    "The eastern facility processed 4,210 tons of material during fiscal 2021,\n"
    "ahead of plan. Another sentence continues the section without numbers.\n"
)
PAGE_3_TAIL = "The committee approved a revised limit of"
PAGE_4_HEAD = "75 million dollars for capital projects beginning next year."
PAGES = [
    "Cover Page\nACME CORP",
    "Table of Contents\n1\n2\n3",
    PAGE_2,
    # furniture after the tail on page 3:
    f"Body text before the break. {PAGE_3_TAIL}\n17\nACME Corp 2021 Form 10-K",
    f"ACME Corp 2021 Form 10-K\n{PAGE_4_HEAD} More body text follows here.",
]
STRADDLE = f"{PAGE_3_TAIL} {PAGE_4_HEAD}"


def test_single_page_candidates_pick_marked_sentences() -> None:
    candidates = single_page_candidates("ACME_2021_10K", PAGES, cap=2)
    assert candidates, "expected at least one candidate"
    first = candidates[0]
    assert first["pages"] == [2]  # cover/ToC skipped
    assert "4,210 tons" in first["evidence"]
    assert first["strata"] == ["single"]


def test_validate_pdf_evidence_single_and_straddle() -> None:
    assert validate_pdf_evidence("The eastern facility processed 4,210 tons", [2], PAGES) == []
    assert validate_pdf_evidence("not on this page", [2], PAGES) != []
    # Straddle: furniture sits between tail and head in raw text, but the
    # per-part rule reconstructs it.
    assert validate_pdf_evidence(STRADDLE, [3, 4], PAGES) == []
    assert validate_pdf_evidence(STRADDLE, [2, 3], PAGES) != []  # wrong pages
    assert validate_pdf_evidence(STRADDLE, [1, 4], PAGES) != []  # non-adjacent
    assert validate_pdf_evidence("x", [99], PAGES) != []  # out of range


def test_pdf_mode_drafting_validates_by_pages_and_keeps_candidate_strata() -> None:
    candidate = {
        "corpus": "test-pdf-inhouse",
        "doc_id": "ACME_2021_10K",
        "pages": [3, 4],
        "evidence": STRADDLE,
        "strata": ["straddle", "page-break"],
        "id": "cafe012345",
    }

    def fake(model: str, prompt: str) -> str:
        return json.dumps(
            {"query": "What capital-projects cap did the committee set?", "answer": "$75 million"}
        )

    drafts, rejects = draft_items(
        [candidate],
        CachedLLM(fake),
        "m",
        {},
        page_texts={"ACME_2021_10K": PAGES},
    )
    assert rejects == []
    (item,) = drafts
    assert item.strata == ["straddle", "page-break"]
    assert item.evidence[0].page == 3
    assert item.reviewed is False

    # Evidence that fails the page rule rejects without a repair retry.
    bad = dict(candidate, evidence="this text is on neither page", id="bad1234567")
    calls: list[str] = []

    def counting(model: str, prompt: str) -> str:
        calls.append(prompt)
        return fake(model, prompt)

    drafts, rejects = draft_items(
        [bad], CachedLLM(counting), "m", {}, page_texts={"ACME_2021_10K": PAGES}
    )
    assert drafts == [] and "not found verbatim" in rejects[0]["reason"]
    assert len(calls) == 1
