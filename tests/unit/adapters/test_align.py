"""Core alignment tests (spec section 7, "Splitter adapters")."""

from __future__ import annotations

import pytest

from supachunk import (
    AlignConfig,
    AlignmentError,
    CanonicalDocument,
    ParserItem,
    Span,
    align,
    build_canonical,
)
from supachunk.adapters.base import align_one


def test_exact_match_for_verbatim_slices(doc: CanonicalDocument) -> None:
    pieces = [doc.text[:50], doc.text[50:120], doc.text[120:]]
    chunks = align(doc, pieces, doc_id="doc-1")
    assert [c.span for c in chunks] == [Span(0, 50), Span(50, 120), Span(120, len(doc.text))]
    assert all(c.alignment_confidence == 1.0 for c in chunks)
    assert all(c.display_text == c.span.slice(doc.text) for c in chunks)
    assert all(c.doc_id == "doc-1" and c.canonical_hash == doc.canonical_hash for c in chunks)


def test_repeated_text_aligns_left_to_right() -> None:
    doc = build_canonical(
        [ParserItem("same words"), ParserItem("same words"), ParserItem("same words")]
    )
    chunks = align(doc, ["same words", "same words", "same words"], doc_id="d")
    starts = [c.span.start for c in chunks]
    assert starts == sorted(starts) and len(set(starts)) == 3


def test_overlapping_chunks_are_supported(doc: CanonicalDocument) -> None:
    pieces = [doc.text[0:60], doc.text[40:110]]
    chunks = align(doc, pieces, doc_id="d")
    assert chunks[0].span == Span(0, 60)
    assert chunks[1].span == Span(40, 110)


def test_fuzzy_fallback_sets_alignment_confidence_below_one(doc: CanonicalDocument) -> None:
    sentence = "Our pricing is usage-based."
    mangled = "Our  pricing is\nusage-based."  # whitespace-altering splitter
    assert mangled not in doc.text
    chunks = align(doc, [mangled], doc_id="d")
    assert chunks[0].display_text == sentence
    assert chunks[0].alignment_confidence == 0.99  # whitespace-only divergence


def test_heavy_whitespace_mangling_still_aligns(doc: CanonicalDocument) -> None:
    """Token-identical chunks align regardless of whitespace distortion."""
    mangled = "Our" + " " * 200 + "pricing\tis usage-based."
    chunks = align(doc, [mangled], doc_id="d")
    assert chunks[0].display_text == "Our pricing is usage-based."
    assert chunks[0].alignment_confidence == 0.99


def test_fuzzy_can_be_disabled(doc: CanonicalDocument) -> None:
    with pytest.raises(AlignmentError):
        align(
            doc,
            ["Our  pricing is\nusage-based."],
            doc_id="d",
            config=AlignConfig(allow_fuzzy=False),
        )


def test_alignment_failure_raises_explicit_error(doc: CanonicalDocument) -> None:
    with pytest.raises(AlignmentError):
        align(doc, ["entirely absent text"], doc_id="d")
    with pytest.raises(AlignmentError):
        align(doc, ["   "], doc_id="d")


def test_min_confidence_threshold_is_respected(doc: CanonicalDocument) -> None:
    # Fuzzy matches carry confidence 0.99; a stricter floor rejects them.
    mangled = "Our  pricing is\nusage-based."
    with pytest.raises(AlignmentError):
        align_one(doc.text, mangled, config=AlignConfig(min_confidence=0.995))


def test_chunk_crossing_page_break_carries_every_page(doc: CanonicalDocument) -> None:
    start = doc.text.index("volume discounts")
    end = doc.text.index("1M tokens") + len("1M tokens")
    chunks = align(doc, [doc.text[start:end]], doc_id="d")
    assert chunks[0].pages == (0, 1)
    assert chunks[0].page_labels == ("2", "3")


def test_pages_and_section_path_resolved_by_bisect(doc: CanonicalDocument) -> None:
    support = doc.text.index("Support is available")
    chunks = align(doc, [doc.text[support : support + 20]], doc_id="d")
    assert chunks[0].section_path == ("2. Support",)
    assert chunks[0].pages == (1,)


def test_chunk_ids_are_deterministic(doc: CanonicalDocument) -> None:
    pieces = [doc.text[:50]]
    first = align(doc, pieces, doc_id="d")[0]
    second = align(doc, pieces, doc_id="d")[0]
    assert first.chunk_id == second.chunk_id


def test_exact_match_after_stripping_splitter_padding(doc: CanonicalDocument) -> None:
    padded = "Our pricing is usage-based.\n"  # trailing newline not in canonical text
    chunks = align(doc, [padded], doc_id="d")
    assert chunks[0].display_text == "Our pricing is usage-based."
    assert chunks[0].alignment_confidence == 1.0


def test_chonkie_adapter_falls_back_when_native_indices_lie(doc: CanonicalDocument) -> None:
    """Duck-typed chunk objects with wrong offsets must not be trusted."""
    from supachunk.adapters.chonkie import align_chonkie

    class FakeChunk:
        def __init__(self, text: str, start: int, end: int) -> None:
            self.text = text
            self.start_index = start
            self.end_index = end

    real = "Our pricing is usage-based."
    start = doc.text.index(real)

    class FakeChunker:
        def chunk(self, text: str) -> list[FakeChunk]:
            return [FakeChunk(real, start + 3, start + 3 + len(real))]  # shifted: lies

    chunks = align_chonkie(doc, FakeChunker(), doc_id="d")
    assert chunks[0].span == Span(start, start + len(real))  # re-aligned, not trusted
    assert chunks[0].display_text == real


def test_chonkie_adapter_rejects_non_text_chunks(doc: CanonicalDocument) -> None:
    from supachunk.adapters.chonkie import align_chonkie

    class WeirdChunker:
        def chunk(self, text: str) -> list[int]:
            return [42]

    with pytest.raises(TypeError):
        align_chonkie(doc, WeirdChunker(), doc_id="d")


def test_repeated_identical_chunks_get_distinct_ids() -> None:
    doc = build_canonical(
        [
            ParserItem("same warning text"),
            ParserItem("filler in between"),
            ParserItem("same warning text"),
        ]
    )
    chunks = align(doc, ["same warning text", "filler in between", "same warning text"], doc_id="d")
    ids = [c.chunk_id for c in chunks]
    assert len(set(ids)) == 3  # duplicates distinguished by occurrence ordinal
    # Re-aligning yields the same ids: ordinals are deterministic.
    again = align(doc, ["same warning text", "filler in between", "same warning text"], doc_id="d")
    assert [c.chunk_id for c in again] == ids
