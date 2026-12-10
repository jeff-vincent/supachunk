"""Default cleaner tests (spec section 10).

Cleaner rules are tested for idempotence and for never removing items the
parser typed as body text.
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from supachunk import (
    CleaningProfile,
    CleaningReport,
    ItemType,
    ParserItem,
    build_canonical,
    default_cleaner,
)

BODY_TYPES = [
    ItemType.PARAGRAPH,
    ItemType.HEADING,
    ItemType.TABLE,
    ItemType.FOOTNOTE,
    ItemType.CAPTION,
]


def clean_text(text: str, item_type: ItemType = ItemType.PARAGRAPH) -> str | None:
    return default_cleaner()(ParserItem(text, item_type=item_type), CleaningReport())


@given(text=st.text(max_size=200))
def test_cleaner_is_idempotent(text: str) -> None:
    once = clean_text(text)
    if once is not None:
        assert clean_text(once) == once


@given(item_type=st.sampled_from(BODY_TYPES))
def test_never_removes_parser_typed_body_text(item_type: ItemType) -> None:
    assert clean_text("Real body content here.", item_type) == "Real body content here."


def test_removes_parser_typed_furniture() -> None:
    report = CleaningReport()
    cleaner = default_cleaner()
    for item_type in (ItemType.PAGE_HEADER, ItemType.PAGE_FOOTER, ItemType.PAGE_NUMBER):
        assert cleaner(ParserItem("ACME Corp", item_type=item_type), report) is None
    assert report.removals_by_rule == {
        "furniture.page_header": 1,
        "furniture.page_footer": 1,
        "furniture.page_number": 1,
    }


def test_dehyphenates_line_broken_words() -> None:
    assert clean_text("volume dis-\ncounts apply") == "volume discounts apply"
    # Ordinary hyphens are preserved.
    assert clean_text("a well-known fact") == "a well-known fact"


def test_removes_cid_artifacts_and_zero_width_chars() -> None:
    assert clean_text("be(cid:72)fore after") == "before after"
    assert clean_text("zero\u200bwidth\u200c gone\ufeff") == "zerowidth gone"
    assert clean_text("ctrl\x00char\x07s") == "ctrlchars"


def test_collapses_whitespace() -> None:
    assert clean_text("  spaced \t out\n\n text  ") == "spaced out text"


def test_inference_rules_are_off_by_default() -> None:
    toc = "Intro .... 1\nPricing ...... 2\nSupport ..... 3"
    assert clean_text(toc) is not None
    assert clean_text("Copyright 2026 ACME. All rights reserved.") is not None


def test_opt_in_toc_detection() -> None:
    profile = CleaningProfile(detect_toc=True)
    report = CleaningReport()
    toc = "Intro .... 1\nPricing ...... 2\nSupport ..... 3"
    assert default_cleaner(profile)(ParserItem(toc), report) is None
    assert report.removals_by_rule["profile.toc"] == 1


def test_opt_in_boilerplate_detection() -> None:
    profile = CleaningProfile(detect_boilerplate=True)
    report = CleaningReport()
    assert (
        default_cleaner(profile)(ParserItem("Copyright 2026 ACME. All rights reserved."), report)
        is None
    )
    assert report.removals_by_rule["profile.boilerplate"] == 1


def test_opt_in_repeated_header_footer_detection() -> None:
    header = "ACME Corp Confidential"
    items = []
    for page in range(4):
        items.append(ParserItem(header, page_index=page))
        items.append(ParserItem(f"Body paragraph for page {page}.", page_index=page))
    profile = CleaningProfile(detect_repeated_headers_footers=True)

    kept = build_canonical(items)
    assert kept.text.count(header) == 4
    dropped = build_canonical(items, profile=profile)
    assert header not in dropped.text
    assert dropped.cleaning_report.removals_by_rule["profile.repeated_header_footer"] == 4
    assert dropped.text.count("Body paragraph") == 4


def test_cleaning_report_counts_removals_per_rule(parser_items) -> None:
    report = build_canonical(parser_items).cleaning_report.removals_by_rule
    assert report["furniture.page_header"] == 1
    assert report["furniture.page_number"] == 1
    assert report["dehyphenation"] == 1


def test_empty_after_cleaning_drops_item() -> None:
    report = CleaningReport()
    assert default_cleaner()(ParserItem("  \u200b  "), report) is None
    assert report.removals_by_rule["empty_after_cleaning"] == 1


def test_repeated_header_detection_spares_headings_and_long_items() -> None:
    heading = "Recurring Heading"
    long_item = "word " * 40
    items = []
    for page in range(4):
        items.append(ParserItem(heading, item_type=ItemType.HEADING, page_index=page))
        items.append(ParserItem(long_item, page_index=page))
    profile = CleaningProfile(detect_repeated_headers_footers=True)
    doc = build_canonical(items, profile=profile)
    assert doc.text.count(heading) == 4  # headings are never frequency-dropped
    assert doc.text.count("word word") >= 4  # long items are not furniture
