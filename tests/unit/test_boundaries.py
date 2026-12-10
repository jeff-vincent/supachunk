"""Boundary index tests (spec sections 6, 7)."""

from __future__ import annotations

from supachunk import CanonicalDocument, Span


def test_paragraph_boundaries_are_segment_boundaries(doc: CanonicalDocument) -> None:
    index = doc.boundary_index
    assert index is not None
    starts = tuple(s.span.start for s in doc.segments.segments)
    ends = tuple(s.span.end for s in doc.segments.segments)
    assert index.paragraph_starts == starts
    assert index.paragraph_ends == ends


def test_sentence_offsets_split_multi_sentence_paragraphs(doc: CanonicalDocument) -> None:
    index = doc.boundary_index
    assert index is not None
    # More sentences than paragraphs: the fixture has multi-sentence items.
    assert len(index.sentence_starts) > len(index.paragraph_starts)
    for start, end in zip(index.sentence_starts, index.sentence_ends, strict=True):
        sentence = doc.text[start:end]
        assert sentence == sentence.strip()
        assert sentence


def test_heading_starts_and_section_tree(doc: CanonicalDocument) -> None:
    index = doc.boundary_index
    assert index is not None
    headings = [s for s in doc.segments.segments if s.item_type.value == "heading"]
    assert index.heading_starts == tuple(h.span.start for h in headings)

    assert [node.title for node in index.section_tree] == ["1. Pricing", "2. Support"]
    pricing, support = index.section_tree
    assert pricing.span.end == support.span.start
    assert support.span.end == len(doc.text)


def test_section_at_returns_deepest_section(doc: CanonicalDocument) -> None:
    index = doc.boundary_index
    assert index is not None
    offset = doc.text.index("Support is available")
    node = index.section_at(offset)
    assert node is not None and node.title == "2. Support"
    assert index.section_at(len(doc.text) + 100) is None


def test_snap_expands_outward_only(doc: CanonicalDocument) -> None:
    index = doc.boundary_index
    assert index is not None
    mid = doc.text.index("usage-based")
    tight = Span(mid + 2, mid + 6)
    for snapped in (index.snap_to_sentence(tight), index.snap_to_paragraph(tight)):
        assert snapped.start <= tight.start
        assert snapped.end >= tight.end


def test_snap_to_sentence_lands_on_sentence_bounds(doc: CanonicalDocument) -> None:
    index = doc.boundary_index
    assert index is not None
    mid = doc.text.index("Enterprise plans")
    snapped = index.snap_to_sentence(Span(mid, mid + 5))
    assert doc.text[snapped.start : snapped.end] == "Enterprise plans include volume discounts."


def test_nested_section_tree() -> None:
    from supachunk import ItemType, ParserItem, build_canonical

    doc = build_canonical(
        [
            ParserItem("1. Top", item_type=ItemType.HEADING, section_path=("1. Top",)),
            ParserItem("Intro text.", section_path=("1. Top",)),
            ParserItem(
                "1.1 Nested",
                item_type=ItemType.HEADING,
                section_path=("1. Top", "1.1 Nested"),
            ),
            ParserItem("Nested text.", section_path=("1. Top", "1.1 Nested")),
            ParserItem("2. Next", item_type=ItemType.HEADING, section_path=("2. Next",)),
            ParserItem("Next text.", section_path=("2. Next",)),
        ]
    )
    index = doc.boundary_index
    assert index is not None
    top, nxt = index.section_tree
    assert top.title == "1. Top" and nxt.title == "2. Next"
    assert [c.title for c in top.children] == ["1.1 Nested"]
    assert top.children[0].span.end == nxt.span.start

    inside_nested = doc.text.index("Nested text.")
    node = index.section_at(inside_nested)
    assert node is not None and node.title == "1.1 Nested" and node.depth == 2
