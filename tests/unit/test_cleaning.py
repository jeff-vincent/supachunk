"""Default cleaner tests (spec section 10).

Cleaner rules are tested for idempotence and for never removing items the
parser typed as body text.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from supachunk import (
    CleaningProfile,
    CleaningReport,
    HyphenationVocabulary,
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


def test_conservative_dehyphenation_keeps_unattested_hyphens() -> None:
    # No vocabulary: conservative mode never joins, only removes the break.
    assert clean_text("forward-\nlooking statements") == "forward-looking statements"
    assert clean_text("volume dis-\ncounts apply") == "volume dis-counts apply"
    # Non-alphabetic contexts keep the hyphen too (aggressive would join them).
    assert clean_text("fiscal 2021-\n2022 period") == "fiscal 2021-2022 period"
    # Ordinary hyphens are preserved.
    assert clean_text("a well-known fact") == "a well-known fact"


def test_conservative_dehyphenation_joins_on_document_attestation() -> None:
    doc = build_canonical(
        [
            ParserItem("A transformation of the business."),
            ParserItem("The transfor-\nmation was complete."),
        ]
    )
    assert "The transformation was complete." in doc.text
    assert doc.cleaning_report.removals_by_rule["dehyphenation.joined"] == 1


def test_conservative_dehyphenation_keeps_inline_attested_hyphenated_form() -> None:
    doc = build_canonical(
        [
            ParserItem("They were co-defendants in the case."),
            ParserItem("The co-\ndefendants appealed."),
        ]
    )
    assert "The co-defendants appealed." in doc.text
    assert doc.cleaning_report.removals_by_rule["dehyphenation.kept"] == 1


def test_conservative_dehyphenation_wordlist() -> None:
    profile = CleaningProfile(dehyphenation_wordlist=frozenset({"Discounts"}))
    report = CleaningReport()
    assert (
        default_cleaner(profile)(ParserItem("volume dis-\ncounts apply"), report)
        == "volume discounts apply"
    )
    assert report.removals_by_rule["dehyphenation.joined"] == 1


def test_conservative_dehyphenation_against_labeled_sample() -> None:
    """H2H addendum A1 acceptance: the FinanceBench-labeled 204-item sample.

    ``conservative`` must keep every hard, ambiguous and unknown item and join
    the soft items, given each item's attestation counts as the vocabulary.
    """
    path = Path(__file__).parent.parent / "fixtures" / "hyphen_labeled_sample.json"
    items = json.loads(path.read_text())
    assert len(items) == 204
    for entry in items:
        prefix, suffix = entry["prefix"], entry["suffix"]
        vocab = HyphenationVocabulary(
            joined_words=frozenset(
                {entry["joined"].lower()} if entry["joined_elsewhere"] else set()
            ),
            inline_hyphenated=frozenset(
                {f"{prefix.lower()}-{suffix.lower()}"} if entry["hyphenated_elsewhere"] else set()
            ),
        )
        cleaned = default_cleaner(vocabulary=vocab)(
            ParserItem(f"{prefix}-\n{suffix}"), CleaningReport()
        )
        expected = prefix + suffix if entry["label"] == "soft" else f"{prefix}-{suffix}"
        assert cleaned == expected, (entry["label"], prefix, suffix)


def test_item_boundary_hyphen_is_never_joined() -> None:
    doc = build_canonical(
        [
            ParserItem("subject to anti-money laundering regu-"),
            ParserItem("lations in several states."),
        ]
    )
    assert "regu-" in doc.text and "regulations" not in doc.text
    assert doc.cleaning_report.removals_by_rule["dehyphenation.item_boundary_kept"] == 1


def test_aggressive_dehyphenation_joins_everything() -> None:
    profile = CleaningProfile(dehyphenate="aggressive")
    report = CleaningReport()
    cleaned = default_cleaner(profile)(ParserItem("volume dis-\ncounts apply"), report)
    assert cleaned == "volume discounts apply"
    assert report.removals_by_rule["dehyphenation.joined"] == 1


def test_dehyphenate_line_breaks_bool_is_deprecated() -> None:
    with pytest.warns(DeprecationWarning):
        cleaner = default_cleaner(CleaningProfile(dehyphenate_line_breaks=True))
    assert cleaner(ParserItem("dis-\ncounts"), CleaningReport()) == "discounts"
    with pytest.warns(DeprecationWarning):
        cleaner = default_cleaner(CleaningProfile(dehyphenate_line_breaks=False))
    assert cleaner(ParserItem("dis-\ncounts"), CleaningReport()) == "dis- counts"


def test_invalid_dehyphenate_mode_rejected() -> None:
    with pytest.raises(ValueError, match="dehyphenate"):
        CleaningProfile(dehyphenate="sometimes")  # type: ignore[arg-type]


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
    # "dis-\ncounts" joins because "Discounts" is attested elsewhere in the doc.
    assert report["dehyphenation.joined"] == 1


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
