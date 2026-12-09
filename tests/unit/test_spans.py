"""Span arithmetic tests."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M1 scaffold: Span not implemented yet")


def test_slice_yields_canonical_text() -> None:
    """canonical[start:end] is the span's text (spec section 6)."""
    raise NotImplementedError


def test_half_open_adjacency_touches_but_does_not_overlap() -> None:
    raise NotImplementedError


def test_union_and_gap_to() -> None:
    raise NotImplementedError


def test_invalid_span_rejected() -> None:
    """start must satisfy 0 <= start <= end."""
    raise NotImplementedError
