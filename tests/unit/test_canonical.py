"""Canonical builder tests (spec section 10).

Property tests over random items and separators: every segment range resolves
to its item text.
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from supachunk import (
    CanonicalDocument,
    CleaningReport,
    ItemType,
    ParserItem,
    build_canonical,
    default_cleaner,
)

# Text that the default cleaner leaves unchanged (no leading/trailing or
# doubled whitespace, no control characters), so slices compare exactly.
clean_words = st.lists(
    st.text(alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd")), min_size=1),
    min_size=1,
    max_size=8,
).map(" ".join)

items_strategy = st.lists(
    st.builds(
        ParserItem,
        text=clean_words,
        item_type=st.sampled_from([ItemType.PARAGRAPH, ItemType.HEADING, ItemType.TABLE]),
        page_index=st.integers(min_value=0, max_value=5),
    ),
    min_size=1,
    max_size=10,
)

separators = st.sampled_from(["\n\n", "\n", " | "])


@given(items=items_strategy, separator=separators)
def test_every_segment_resolves_to_its_item_text(items: list[ParserItem], separator: str) -> None:
    doc = build_canonical(items, separator=separator)
    report = CleaningReport()
    cleaner = default_cleaner()
    cleaned = [cleaner(item, report) for item in items]
    assert len(doc.segments.segments) == len(cleaned)
    for seg, text in zip(doc.segments.segments, cleaned, strict=True):
        assert seg.span.slice(doc.text) == text


@given(items=items_strategy, separator=separators)
def test_segments_are_ordered_and_non_overlapping(items: list[ParserItem], separator: str) -> None:
    doc = build_canonical(items, separator=separator)
    segments = doc.segments.segments
    for before, after in zip(segments, segments[1:], strict=False):
        assert before.span.end <= after.span.start


def test_canonical_hash_is_stable(parser_items: list[ParserItem]) -> None:
    a = build_canonical(parser_items)
    b = build_canonical(parser_items)
    assert a.canonical_hash == b.canonical_hash
    assert a.text == b.text
    changed = build_canonical(parser_items + [ParserItem("Extra paragraph.")])
    assert changed.canonical_hash != a.canonical_hash


def test_page_records_carry_index_and_printed_label(doc: CanonicalDocument) -> None:
    labelled = [s for s in doc.segments.segments if s.page_label is not None]
    assert labelled, "fixture must include printed labels"
    page_one = [s for s in doc.segments.segments if s.page_index == 1]
    assert all(s.page_label == "3" for s in page_one)


def test_custom_cleaner_overrides_default(parser_items: list[ParserItem]) -> None:
    def shouting(item: ParserItem, report: CleaningReport) -> str | None:
        report.record("shouting")
        return item.text.upper().strip()

    doc = build_canonical(parser_items, cleaner=shouting)
    # The custom cleaner replaced the default entirely: furniture survives.
    assert "ACME CORP" in doc.text
    assert doc.cleaning_report.removals_by_rule["shouting"] == len(parser_items)


def test_cleaning_runs_before_concatenation_so_spans_need_no_remapping(
    doc: CanonicalDocument,
) -> None:
    # The de-hyphenated word appears in canonical text, and the segment that
    # contains it still slices exactly.
    assert "discounts" in doc.text
    assert "dis-\ncounts" not in doc.text
    for seg in doc.segments.segments:
        assert seg.span.slice(doc.text) == seg.span.slice(doc.text).strip()


def test_segment_lookups_by_bisect(doc: CanonicalDocument) -> None:
    first = doc.segments.segments[0]
    assert doc.segments.segment_at(first.span.start) is first
    # Offsets inside the separator resolve to the preceding segment.
    assert doc.segments.segment_at(first.span.end) is first
    assert doc.segments.section_path_at(first.span.start) == first.section_path


def test_empty_items_produce_empty_document() -> None:
    doc = build_canonical([])
    assert doc.text == ""
    assert doc.segments.segments == ()


def test_segment_at_edge_cases(doc: CanonicalDocument) -> None:
    import pytest

    from supachunk import SegmentTable

    with pytest.raises(IndexError):
        SegmentTable(()).segment_at(0)
    assert doc.segments.segment_at(-5) is doc.segments.segments[0]
