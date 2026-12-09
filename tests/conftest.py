"""Shared fixtures for the supachunk test suite."""

from __future__ import annotations

import pytest

from supachunk import ItemType, ParserItem


@pytest.fixture
def parser_items() -> list[ParserItem]:
    """A small two-page document with a heading, body text and furniture."""
    return [
        ParserItem("ACME Corp", item_type=ItemType.PAGE_HEADER, page_index=0),
        ParserItem(
            "1. Pricing", item_type=ItemType.HEADING, page_index=0, section_path=("1. Pricing",)
        ),
        ParserItem(
            "Our pricing is usage-based. Enterprise plans include volume dis-\ncounts.",
            item_type=ItemType.PARAGRAPH,
            page_index=0,
            section_path=("1. Pricing",),
        ),
        ParserItem("2", item_type=ItemType.PAGE_NUMBER, page_index=0, page_label="2"),
        ParserItem(
            "Discounts apply from 1M tokens per month.",
            item_type=ItemType.PARAGRAPH,
            page_index=1,
            page_label="3",
            section_path=("1. Pricing",),
        ),
        ParserItem(
            "See appendix A.",
            item_type=ItemType.FOOTNOTE,
            page_index=1,
            page_label="3",
            section_path=("1. Pricing",),
        ),
    ]
