"""T6 acceptance: toy tests proving each vendor class is used and behaves as
documented (offline: fake embedder, programmatic DoclingDocument).

- the window replaces its sentence,
- auto-merge promotes a parent when the sibling ratio is met,
- the parent retriever returns parent text for a child hit,
- the hybrid chunker respects max_tokens and exposes zero-indexed pages.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from support import fake_encode

from h2h.arms import make_arm
from h2h.corpora import PreparedCorpusData, PreparedDoc
from h2h.embed import CachedEmbedder
from h2h.packing import enforce_budget
from h2h.tokens import count_tokens
from supachunk import ItemType, ParserItem


def prose_corpus() -> PreparedCorpusData:
    """Three documents; the fake embedder's bag-of-words geometry makes
    queries about distinctive words hit the right sentences."""
    docs = []
    texts = {
        "doc-turbine": (
            "The turbine hall houses the main generator. "
            "Routine inspection covers the bearing assembly every month. "
            "The zorblax coupling torque is 77 newton meters exactly. "
            "Lubricant grade NLGI-2 applies to all grease points. "
            "Cooling water flow must exceed 40 liters per second."
        ),
        "doc-pump": (
            "The feed pump uses a magnetic drive. "
            "Impeller clearance is set at commissioning. "
            "Shaft runout above 0.05 millimeters requires replacement."
        ),
        "doc-filters": (
            "Filter cartridges are replaced quarterly. "
            "Differential pressure above 2 bar indicates clogging."
        ),
    }
    for doc_id, text in texts.items():
        docs.append(
            PreparedDoc(
                doc_id=doc_id,
                raw_text=text,
                items=(ParserItem(text, item_type=ItemType.PARAGRAPH),),
            )
        )
    return PreparedCorpusData(corpus_id="toy3", docs=tuple(docs))


def embedder() -> CachedEmbedder:
    return CachedEmbedder("fake", fake_encode)


QUERY = "What is the zorblax coupling torque?"


def test_li_window_replaces_sentence_with_window() -> None:
    arm = make_arm("li-window")
    arm.build(prose_corpus(), embedder(), {"window_size": 2, "k": 2})
    result = arm.retrieve(QUERY, 800)
    # The retrieval record is the single embedded sentence...
    top = result.retrieved[0]
    assert top.doc_id == "doc-turbine"
    assert "zorblax" in top.text and "bearing assembly" not in top.text
    # ...and the vendor postprocessor replaced it with its window.
    window_passage = result.passages[0].text
    assert "zorblax" in window_passage
    assert "bearing assembly" in window_passage  # neighbor sentence pulled in
    assert len(window_passage) > len(top.text)


def test_li_automerge_promotes_parent_when_siblings_hit() -> None:
    arm = make_arm("li-automerge")
    # Tiny chunk sizes force a hierarchy even on a short document; several
    # sibling leaves around "zorblax ... torque ... newton" must hit.
    arm.build(
        prose_corpus(),
        embedder(),
        {"chunk_sizes": [128, 32, 8], "chunk_overlap": 0, "k": 8, "simple_ratio_thresh": 0.3},
    )
    result = arm.retrieve("zorblax coupling torque newton meters bearing assembly", 800)
    leaf_texts = [u.text for u in result.retrieved]
    merged_texts = [p.text for p in result.passages]
    assert merged_texts, "auto-merge returned nothing"
    # A merged passage is strictly larger than any single hitting leaf.
    assert max(len(t) for t in merged_texts) > max(len(t) for t in leaf_texts)


def test_lc_parent_returns_parent_text_for_child_hit() -> None:
    arm = make_arm("lc-parent")
    arm.build(prose_corpus(), embedder(), {"child_tokens": 16, "parent_tokens": 512, "k": 2})
    result = arm.retrieve(QUERY, 800)
    child = result.retrieved[0]
    parent = result.passages[0]
    assert child.doc_id == "doc-turbine" and parent.doc_id == "doc-turbine"
    assert "zorblax" in child.text and "zorblax" in parent.text
    assert len(parent.text) > len(child.text)  # the parent, not the child, is returned
    assert child.text in parent.text.replace("\n", " ") or child.text in parent.text


def _docling_document():
    """A programmatic two-page DoclingDocument (no parser, no models)."""
    from docling_core.types.doc.base import BoundingBox
    from docling_core.types.doc.document import DoclingDocument, ProvenanceItem

    doc = DoclingDocument(name="toy")
    doc.add_page(page_no=1, size={"width": 600, "height": 800})  # type: ignore[arg-type]
    doc.add_page(page_no=2, size={"width": 600, "height": 800})  # type: ignore[arg-type]
    box = BoundingBox(l=0, t=0, r=600, b=100)

    def prov(page: int) -> ProvenanceItem:
        return ProvenanceItem(page_no=page, bbox=box, charspan=(0, 0))

    doc.add_heading("Maintenance", prov=prov(1))
    doc.add_text(
        label="text",
        text="The zorblax coupling torque is 77 newton meters exactly. " * 3,
        prov=prov(1),
    )
    doc.add_text(
        label="text",
        text="Cooling water flow must exceed 40 liters per second at all times. " * 3,
        prov=prov(2),
    )
    return doc


def test_docling_hybrid_respects_max_tokens_and_pages(tmp_path: Path) -> None:
    pytest.importorskip("docling_core")
    from h2h.arms.docling_hybrid import chunk_pages_zero_indexed, make_chunker

    document = _docling_document()
    chunker = make_chunker(max_tokens=48, merge_peers=True)
    chunks = list(chunker.chunk(document))
    assert chunks
    for chunk in chunks:
        assert count_tokens(chunker.contextualize(chunk)) <= 48 + 16  # heading context on top
        assert count_tokens(chunk.text) <= 48
    pages = [chunk_pages_zero_indexed(c) for c in chunks]
    assert all(p is not None for p in pages)
    flat = {p for ps in pages for p in ps or ()}
    assert flat <= {0, 1} and 0 in flat and 1 in flat  # zero-indexed, both pages seen


def test_docling_hybrid_arm_end_to_end_via_cached_document(tmp_path: Path) -> None:
    """The arm consumes its own .dldoc.json cache, so no converter runs."""
    source = tmp_path / "toy.pdf"
    source.write_bytes(b"%PDF-1.4 placeholder")  # never parsed: cache is fresh
    cache = source.with_suffix(source.suffix + ".dldoc.json")
    cache.write_text(_docling_document().model_dump_json(), encoding="utf-8")

    doc = PreparedDoc(doc_id="toy", raw_text="", items=(), source_path=source)
    corpus = PreparedCorpusData(corpus_id="toy-pdf", docs=(doc,))
    arm = make_arm("docling-hybrid")
    arm.build(corpus, embedder(), {"max_tokens": 48, "k": 3})
    result = arm.retrieve(QUERY, 200)
    assert result.passages and result.passages[0].pages is not None
    assert "zorblax" in result.context
    _, overflowed = enforce_budget(result.context, 200)
    assert not overflowed
