"""Canonical builder tests (spec section 10).

Property tests over random items and separators will use Hypothesis once the
builder exists: every segment range must resolve to its item text.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M1 scaffold: build_canonical not implemented yet")


def test_every_segment_resolves_to_its_item_text(parser_items) -> None:
    """For each segment, canonical[span] == cleaned item text."""
    raise NotImplementedError


def test_segments_are_ordered_and_non_overlapping(parser_items) -> None:
    raise NotImplementedError


def test_canonical_hash_is_stable(parser_items) -> None:
    """Same items -> same canonical_hash across builds."""
    raise NotImplementedError


def test_page_records_carry_index_and_printed_label(parser_items) -> None:
    """PDF index and printed label both survive when the parser supplies them."""
    raise NotImplementedError


def test_custom_cleaner_overrides_default(parser_items) -> None:
    raise NotImplementedError


def test_cleaning_runs_before_concatenation_so_spans_need_no_remapping(parser_items) -> None:
    raise NotImplementedError
