"""Core alignment tests (spec section 7, "Splitter adapters")."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M3 scaffold: align() not implemented yet")


def test_exact_match_for_verbatim_slices() -> None:
    raise NotImplementedError


def test_repeated_text_aligns_left_to_right() -> None:
    raise NotImplementedError


def test_fuzzy_fallback_sets_alignment_confidence_below_one() -> None:
    raise NotImplementedError


def test_alignment_failure_raises_explicit_error() -> None:
    raise NotImplementedError


def test_chunk_crossing_page_break_carries_every_page(parser_items) -> None:
    raise NotImplementedError


def test_pages_and_section_path_resolved_by_bisect(parser_items) -> None:
    raise NotImplementedError
