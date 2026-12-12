"""Tests for review r1.2 items 3-6: input manifest, public-index restriction,
reserve straddle extraction, tuning trajectory."""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import pytest
from test_corpora import make_pdf
from test_pdf_candidates import PAGES

import h2h.inputs as inputs_module
from h2h.corpora import bench_module
from h2h.corpora.pdf import load_pdf_corpus
from h2h.inputs import freeze_inputs, verify_inputs
from h2h.pdf_candidates import cross_page_candidates
from h2h.tune import tune_arm

# --- item 3: inputs manifest ---


@pytest.fixture
def fake_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path
    data = repo / "benchmarks" / "data"
    (data / "prose_prep").mkdir(parents=True)
    (data / "pdf_inhouse" / "out").mkdir(parents=True)
    (data / "pdf_inhouse" / "selected").mkdir()
    (data / "financebench" / "data").mkdir(parents=True)
    (data / "financebench" / "pdfs").mkdir()
    (data / "prose_prep" / "normalized_docs_test-prose-a.jsonl").write_text("{}\n")
    (data / "prose_prep" / "normalized_docs_test-prose-b.jsonl").write_text("{}\n")
    (data / "pdf_inhouse" / "out" / "page_texts.jsonl").write_text("{}\n")
    (data / "financebench" / "data" / "financebench_open_source.jsonl").write_text(
        json.dumps(
            {
                "financebench_id": "x",
                "question": "q",
                "answer": "a",
                "evidence": [
                    {"doc_name": "ACME_2021_10K", "evidence_page_num": 0, "evidence_text": "t"}
                ],
            }
        )
        + "\n"
    )
    make_pdf(data / "financebench" / "pdfs" / "ACME_2021_10K.pdf", ["hello world"])
    make_pdf(data / "pdf_inhouse" / "selected" / "PAPER_ONE.pdf", ["body text"])
    manifest = repo / "manifest.json"
    monkeypatch.setattr(inputs_module, "REPO_ROOT", repo)
    monkeypatch.setattr(inputs_module, "MANIFEST_PATH", manifest)
    return repo


def test_freeze_then_verify_roundtrip(fake_inputs: Path) -> None:
    path = freeze_inputs()
    manifest = json.loads(path.read_text())
    assert any("ACME_2021_10K.pdf" in key for key in manifest)
    assert any("PAPER_ONE.pdf" in key for key in manifest)
    assert verify_inputs() == []


def test_verify_detects_tampering_and_missing_manifest(fake_inputs: Path) -> None:
    assert any("freeze-inputs" in p for p in verify_inputs())  # not frozen yet
    freeze_inputs()
    target = (
        fake_inputs / "benchmarks" / "data" / "prose_prep" / "normalized_docs_test-prose-a.jsonl"
    )
    target.write_text('{"tampered": true}\n')
    assert any("hash mismatch" in p for p in verify_inputs())


def test_verify_detects_unfrozen_extras(fake_inputs: Path) -> None:
    freeze_inputs()
    extra = fake_inputs / "benchmarks" / "data" / "pdf_inhouse" / "selected" / "NEW_DOC.pdf"
    make_pdf(extra, ["sneaky new input"])
    assert any("unfrozen" in p for p in verify_inputs())


# --- item 4: public-index restriction ---


def test_load_pdf_corpus_doc_ids_filter(tmp_path: Path) -> None:
    corpus_module = bench_module("corpus")
    for stem in ("REFERENCED_10K", "UNREFERENCED_10K"):
        pdf = tmp_path / f"{stem}.pdf"
        make_pdf(pdf, [f"{stem} body"])
        cached = corpus_module.BenchDoc(doc_id=stem, product=stem, items=[], raw_pages=["x"])
        pdf.with_suffix(".parsed.pkl").write_bytes(pickle.dumps(cached))
    corpus = load_pdf_corpus("public", tmp_path, doc_ids=["REFERENCED_10K"])
    assert corpus.doc_ids() == ["REFERENCED_10K"]  # in-house doc excluded
    with pytest.raises(FileNotFoundError, match="missing PDFs"):
        load_pdf_corpus("public", tmp_path, doc_ids=["REFERENCED_10K", "ABSENT_10K"])


# --- item 6: reserve straddle extraction ---


def test_cross_page_candidates_assemble_across_the_break() -> None:
    # Faithful to the prep rules: the page ends mid-sentence, numeric-only
    # furniture is dropped, and the next page resumes in lowercase.
    pages = [
        "Cover Page\nACME CORP",
        "Intro text that is complete.",
        "Earlier sentence ends here.\nThe committee approved a revised limit of\n17",
        "seventy-five million dollars for capital projects beginning in the next fiscal year.\n18",
    ]
    candidates = cross_page_candidates("ACME_2021_10K", pages, cap=3)
    assert candidates, "expected the planted straddle"
    straddle = candidates[0]
    assert straddle["pages"] == [2, 3]
    assert straddle["evidence"].startswith("The committee approved")
    assert "seventy-five million" in straddle["evidence"]
    assert straddle["strata"] == ["straddle", "page-break"]
    # Exclusion by id works (reserve must stay disjoint).
    excluded = cross_page_candidates("ACME_2021_10K", pages, cap=3, exclude_ids={straddle["id"]})
    assert straddle["id"] not in {c["id"] for c in excluded}
    # The shared adversarial fixture is correctly skipped: non-numeric
    # furniture at the break and a digit-starting resume violate the rules.
    assert cross_page_candidates("ACME_2021_10K", list(PAGES), cap=3) == []


# --- item 5: tuning trajectory ---


def test_tune_arm_records_trajectory_and_coverage(monkeypatch: pytest.MonkeyPatch) -> None:
    from support import fake_encode

    from h2h.corpora import PreparedCorpusData, PreparedDoc
    from h2h.embed import CachedEmbedder
    from h2h.gold import Evidence, GoldItem
    from supachunk import ParserItem

    text = "The torque limit is 41 newton meters. Filters are replaced quarterly."
    corpus = PreparedCorpusData("dev-x", (PreparedDoc("d", text, (ParserItem(text),)),))
    gold = [
        GoldItem(
            id="g1",
            corpus="dev-x",
            doc_id="d",
            query="What is the torque limit?",
            answer="41 newton meters",
            evidence=[Evidence("d", "The torque limit is 41 newton meters.")],
            split="dev",
            reviewed=True,
        )
    ]
    report = tune_arm(
        "naive",
        [corpus],
        {"dev-x": gold},
        CachedEmbedder("fake", fake_encode),
        eval_budget=4,
    )
    assert report["arm"] == "naive"
    assert report["evaluations"] == 4
    assert 0 < report["coverage"] <= 1
    assert len(report["trajectory"]) == 4
    best_values = [t["best_containment"] for t in report["trajectory"]]
    assert best_values == sorted(best_values)  # best-so-far is monotone
    assert isinstance(report["still_rising"], bool)
    assert report["best"]["containment"] == best_values[-1]
