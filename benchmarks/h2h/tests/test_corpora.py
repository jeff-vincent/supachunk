"""T2 acceptance: corpus loaders on generated fixtures (offline, no Docling models).

The PDF fixtures are generated with PyMuPDF; the Docling path is exercised
through the M6 loader's disk cache (a pre-seeded ``.parsed.pkl``), which is
exactly how real runs avoid re-parsing.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import pytest

from h2h.corpora import PreparedDoc, bench_module, prepare_input
from h2h.corpora.financebench import (
    dry_run,
    load_questions,
    referenced_pdfs,
    soft_coverage,
    to_gold,
)
from h2h.corpora.markdown import load_markdown_corpus
from h2h.corpora.pdf import load_pdf_corpus, pypdf_pages
from supachunk import ItemType, ParserItem


def make_pdf(path: Path, pages: list[str]) -> None:
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        y = 72
        for line in text.splitlines():
            page.insert_text((72, y), line)
            y += 14
    doc.save(str(path))
    doc.close()


# --- markdown ---


def test_markdown_corpus_loads_typed_items(tmp_path: Path) -> None:
    (tmp_path / "guide").mkdir()
    (tmp_path / "guide" / "intro.md").write_text(
        "# Setup\n\nInstall the package.\n\n## Usage\n\nCall the function.\n",
        encoding="utf-8",
    )
    corpus = load_markdown_corpus("test-prose-x", tmp_path)
    assert corpus.doc_ids() == ["guide/intro"]
    doc = corpus["guide/intro"]
    assert doc.raw_text.startswith("# Setup")  # verbatim condition-B input
    assert doc.raw_pages is None
    headings = [i for i in doc.items if i.item_type is ItemType.HEADING]
    assert [h.text for h in headings] == ["Setup", "Usage"]
    paragraphs = [i for i in doc.items if i.item_type is ItemType.PARAGRAPH]
    assert paragraphs[0].section_path == ("Setup",)
    assert paragraphs[1].section_path == ("Setup", "Usage")


def test_markdown_corpus_requires_files(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_markdown_corpus("empty", tmp_path)


# --- pdf ---


def test_pypdf_pages_extracts_generated_pdf(tmp_path: Path) -> None:
    pdf = tmp_path / "doc.pdf"
    make_pdf(pdf, ["alpha page one text", "beta page two text"])
    pages = pypdf_pages(pdf)
    assert len(pages) == 2
    assert "alpha page one" in pages[0] and "beta page two" in pages[1]


def test_pdf_corpus_via_docling_cache(tmp_path: Path) -> None:
    """The loader consumes the M6 disk-cache format without invoking Docling."""
    corpus_module = bench_module("corpus")
    pdf = tmp_path / "paper.pdf"
    make_pdf(pdf, ["Body text here.", "Second page body."])
    cached = corpus_module.BenchDoc(
        doc_id="paper",
        product="paper",
        items=[
            ParserItem("Running Header", item_type=ItemType.PAGE_HEADER, page_index=0),
            ParserItem("Body text here.", item_type=ItemType.PARAGRAPH, page_index=0),
            ParserItem("Second page body.", item_type=ItemType.PARAGRAPH, page_index=1),
        ],
        raw_pages=["Running Header\nBody text here.", "Running Header\nSecond page body."],
    )
    pdf.with_suffix(".parsed.pkl").write_bytes(pickle.dumps(cached))

    corpus = load_pdf_corpus("test-pdf-x", tmp_path)
    doc = corpus["paper"]
    assert doc.raw_pages is not None and len(doc.raw_pages) == 2
    assert "Running Header" in doc.raw_text  # naive input keeps furniture inline
    assert doc.items[0].item_type is ItemType.PAGE_HEADER
    assert doc.source_path == pdf


def test_prepare_input_drops_furniture_and_groups_pages() -> None:
    doc = PreparedDoc(
        doc_id="d",
        raw_text="",
        items=(
            ParserItem("Header", item_type=ItemType.PAGE_HEADER, page_index=0),
            ParserItem("First para.", page_index=0),
            ParserItem("Second para.", page_index=0),
            ParserItem("3", item_type=ItemType.PAGE_NUMBER, page_index=0),
            ParserItem("Next page para.", page_index=1),
        ),
    )
    assert prepare_input(doc) == [
        (0, "First para.\n\nSecond para."),
        (1, "Next page para."),
    ]


# --- financebench ---

EVIDENCE = "Total net revenue was 4,521 million dollars in fiscal 2021."


@pytest.fixture
def fb_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "financebench"
    (repo / "data").mkdir(parents=True)
    (repo / "pdfs").mkdir()
    make_pdf(
        repo / "pdfs" / "ACME_2021_10K.pdf",
        ["Cover page only.", EVIDENCE + "\nOther page two lines."],
    )
    rows = [
        {
            "financebench_id": "financebench_id_00001",
            "question": "What was ACME's total net revenue in fiscal 2021?",
            "answer": "$4,521 million",
            "question_type": "metrics-generated",
            "evidence": [
                {
                    "doc_name": "ACME_2021_10K",
                    "evidence_page_num": 1,  # zero-indexed: the second page
                    "evidence_text": EVIDENCE,
                }
            ],
        },
        {
            "financebench_id": "financebench_id_00002",
            "question": "A question whose PDF is not downloaded?",
            "answer": "n/a",
            "question_type": "novel-generated",
            "evidence": [
                {"doc_name": "MISSING_2020_10K", "evidence_page_num": 0, "evidence_text": "x"}
            ],
        },
    ]
    (repo / "data" / "financebench_open_source.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows), encoding="utf-8"
    )
    return repo


def test_financebench_loader_uses_real_keys(fb_repo: Path) -> None:
    questions = load_questions(fb_repo)
    assert [q.financebench_id for q in questions] == [
        "financebench_id_00001",
        "financebench_id_00002",
    ]
    assert questions[0].evidence[0].page == 1
    assert referenced_pdfs(questions) == ["ACME_2021_10K", "MISSING_2020_10K"]


def test_financebench_gold_mapping_matches_schema(fb_repo: Path) -> None:
    gold = to_gold(load_questions(fb_repo))[0]
    assert gold["corpus"] == "test-pdf-public"
    assert gold["evidence"] == [{"doc_id": "ACME_2021_10K", "text": EVIDENCE, "page": 1}]
    assert gold["split"] == "test" and gold["reviewed"] is True
    assert gold["any_of"] is False


def test_financebench_dry_run_scores_evidence_on_its_page(fb_repo: Path) -> None:
    report = dry_run(fb_repo)
    assert report["questions"] == 2
    assert report["referenced_pdfs"] == 2 and report["pdfs_present"] == 1
    assert report["evidence_items_scored"] == 1  # the missing PDF is excluded
    assert report["strict_containment_share"] == {"pypdf": 1.0, "pymupdf": 1.0}
    assert report["soft_coverage_0.8_share"] == {"pypdf": 1.0, "pymupdf": 1.0}


def test_soft_coverage_is_multiset_token_share() -> None:
    assert soft_coverage("alpha beta gamma", "alpha beta gamma delta") == 1.0
    assert soft_coverage("alpha beta gamma delta5", "alpha beta") == pytest.approx(0.5)
    assert soft_coverage("", "anything") == 1.0
    # Repeated tokens need matching multiplicity: one "5" of {5,5,5,rises}.
    assert soft_coverage("5 5 5 rises", "only one 5 here") == pytest.approx(0.25)
