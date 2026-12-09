"""Boundary index tests (spec sections 6, 7)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M1 scaffold: boundary index not implemented yet")


def test_sentence_paragraph_heading_offsets(parser_items) -> None:
    raise NotImplementedError


def test_section_tree_from_heading_segments(parser_items) -> None:
    raise NotImplementedError


def test_snap_expands_outward_only(parser_items) -> None:
    """Snapping never shrinks a span."""
    raise NotImplementedError
