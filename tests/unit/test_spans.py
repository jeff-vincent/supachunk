"""Span arithmetic tests."""

from __future__ import annotations

import pytest

from supachunk import Span


def test_slice_yields_canonical_text() -> None:
    text = "The quick brown fox."
    assert Span(4, 9).slice(text) == "quick"
    assert len(Span(4, 9)) == 5


def test_half_open_adjacency_touches_but_does_not_overlap() -> None:
    a, b = Span(0, 10), Span(10, 20)
    assert a.touches(b) and b.touches(a)
    assert not a.overlaps(b) and not b.overlaps(a)
    assert Span(0, 11).overlaps(Span(10, 20))


def test_union_and_gap_to() -> None:
    assert Span(0, 10).union(Span(10, 20)) == Span(0, 20)
    assert Span(5, 15).union(Span(0, 10)) == Span(0, 15)
    assert Span(0, 10).gap_to(Span(15, 20)) == 5
    assert Span(15, 20).gap_to(Span(0, 10)) == 5
    assert Span(0, 10).gap_to(Span(5, 20)) == 0
    with pytest.raises(ValueError):
        Span(0, 10).union(Span(15, 20))


def test_empty_span_is_valid_but_overlaps_nothing() -> None:
    empty = Span(5, 5)
    assert len(empty) == 0
    assert not empty.overlaps(Span(0, 10))


def test_invalid_span_rejected() -> None:
    with pytest.raises(ValueError):
        Span(5, 4)
    with pytest.raises(ValueError):
        Span(-1, 4)


def test_spans_order_by_start_then_end() -> None:
    assert sorted([Span(5, 9), Span(0, 3), Span(0, 2)]) == [Span(0, 2), Span(0, 3), Span(5, 9)]
