"""T11 acceptance: the experiment runner and the secondary-experiment
helpers produce their tables (offline, fake embedder, toy corpus)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from support import fake_encode

from h2h.corpora import PreparedCorpusData, PreparedDoc
from h2h.embed import CachedEmbedder
from h2h.experiments import (
    EDIT_PARAGRAPH,
    RunConfig,
    edited_corpus,
    matched_input_corpus,
    reembed_fraction,
    run_flows,
)
from h2h.gold import Evidence, GoldItem
from supachunk import ItemType, ParserItem

PARA_A = "The Alpha valve maximum rated flow is 500 liters per minute."
PARA_B = "Seal replacement torque for the access cover fastener is 41 newton meters."
PARA_C = "Filter cartridges are replaced quarterly during routine service."


def corpus() -> PreparedCorpusData:
    return PreparedCorpusData(
        "toy",
        (
            PreparedDoc(
                doc_id="doc-a",
                raw_text=PARA_A + "\n\n" + PARA_B,
                items=(
                    ParserItem("Running Header", item_type=ItemType.PAGE_HEADER, page_index=0),
                    ParserItem(PARA_A, page_index=0),
                    ParserItem(PARA_B, page_index=1),
                ),
                raw_pages=(PARA_A, PARA_B),
            ),
            PreparedDoc(
                doc_id="doc-b",
                raw_text=PARA_C,
                items=(ParserItem(PARA_C, page_index=0),),
                raw_pages=(PARA_C,),
            ),
        ),
    )


def gold() -> list[GoldItem]:
    return [
        GoldItem(
            id="q-torque",
            corpus="toy",
            doc_id="doc-a",
            query="What is the torque for the access cover fastener?",
            answer="41 newton meters",
            evidence=[Evidence("doc-a", PARA_B)],
            strata=["single"],
            split="dev",
            reviewed=True,
        ),
        GoldItem(
            id="q-filters",
            corpus="toy",
            doc_id="doc-b",
            query="How often are filter cartridges replaced?",
            answer="quarterly",
            evidence=[Evidence("doc-b", PARA_C)],
            strata=["single"],
            split="dev",
            reviewed=True,
        ),
    ]


def embedder() -> CachedEmbedder:
    return CachedEmbedder("fake", fake_encode)


def test_run_flows_writes_records_contexts_summary(tmp_path: Path) -> None:
    config = RunConfig(
        arms={"naive": {"chunk_tokens": 48, "k": 2}, "sc": {"chunk_tokens": 48, "k": 2}},
        budgets=[120, 800],
        label="toy-run",
    )
    summary = run_flows([corpus()], gold(), embedder(), config, tmp_path)
    records = [json.loads(line) for line in (tmp_path / "records.jsonl").read_text().splitlines()]
    contexts = [json.loads(line) for line in (tmp_path / "contexts.jsonl").read_text().splitlines()]
    assert len(records) == len(contexts) == 2 * 2 * 2  # arms x budgets x queries
    on_disk = json.loads((tmp_path / "summary.json").read_text())
    assert on_disk == summary
    naive_800 = summary["arms"]["naive"]["800"]
    assert naive_800["n"] == 2
    assert naive_800["containment"] == 1.0  # tiny corpus: evidence always fits at 800
    assert naive_800["overflows"] == 0
    assert naive_800["per_stratum_containment"] == {"single": 1.0}
    assert summary["arms"]["sc"]["800"]["containment"] == 1.0
    # Contexts are the exact scored strings.
    for row in contexts:
        assert isinstance(row["context"], str) and len(row["context_sha"]) == 64


def test_matched_input_drops_furniture_for_every_arm() -> None:
    matched = matched_input_corpus(corpus())
    assert matched.corpus_id == "toy-matched"
    doc = matched["doc-a"]
    assert "Running Header" not in doc.raw_text  # condition A: cleaned input
    assert doc.raw_pages is not None and len(doc.raw_pages) == 2
    assert all(i.item_type is ItemType.PARAGRAPH for i in doc.items)


def test_edited_corpus_positions() -> None:
    top = edited_corpus(corpus(), "top")
    end = edited_corpus(corpus(), "end")
    assert top["doc-a"].raw_text.startswith(EDIT_PARAGRAPH)
    assert end["doc-a"].raw_text.endswith(EDIT_PARAGRAPH)
    assert top["doc-a"].items[0].text == EDIT_PARAGRAPH


def test_reembed_fraction_distinguishes_identities() -> None:
    base = corpus()
    end_edit = reembed_fraction(
        "naive", {"chunk_tokens": 32}, base, edited_corpus(base, "end"), embedder
    )
    top_edit = reembed_fraction(
        "naive", {"chunk_tokens": 32}, base, edited_corpus(base, "top"), embedder
    )
    for result in (end_edit, top_edit):
        assert 0.0 < result["content_hash"] <= 1.0  # the new paragraph embeds
        assert result["native"] is not None
        # Positional identity re-embeds at least as much as content identity.
        assert result["native"] >= result["content_hash"]
    # A top insertion shifts positions; an end insertion does not.
    assert top_edit["native"] >= end_edit["native"]


def test_supachunk_native_identity_is_content_hashed() -> None:
    # Review fix: supachunk's identity is the content-hashed chunk_id, so a
    # top insertion must not charge it positional re-embedding costs the way
    # it charges a positional arm. Needs a doc with stable per-paragraph
    # chunks: paragraphs shorter than the chunk size, so only positions shift.
    paragraphs = [
        f"Paragraph {i} describes maintenance step number {i} for the unit in considerable "
        f"detail, covering the inspection sequence, lubrication points and torque checks "
        f"required before step {i + 1} may begin."
        for i in range(8)
    ]
    doc = PreparedDoc(
        doc_id="doc-long",
        raw_text="\n\n".join(paragraphs),
        items=tuple(ParserItem(p, page_index=0) for p in paragraphs),
    )
    base = PreparedCorpusData("toy-long", (doc,))
    edited = edited_corpus(base, "top")
    naive = reembed_fraction("naive", {"chunk_tokens": 32}, base, edited, embedder)
    sc = reembed_fraction("sc", {"chunk_tokens": 32}, base, edited, embedder)
    assert naive["native"] is not None and sc["native"] is not None
    # Positional identity re-embeds nearly everything after a top insertion;
    # content-hashed identity re-embeds only the new content.
    assert naive["native"] > 0.8
    assert sc["native"] < 0.5
    assert sc["native"] == pytest.approx(sc["content_hash"], abs=0.2)
