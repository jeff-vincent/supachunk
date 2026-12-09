"""Stitching tests (spec section 10).

Cases: overlapping, adjacent, gap-bridged, footnote-blocked and cross-document,
plus budget and ordering behaviour.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M4 scaffold: stitch() not implemented yet")


def test_overlapping_spans_union_into_one_passage() -> None:
    raise NotImplementedError


def test_adjacent_spans_merge() -> None:
    raise NotImplementedError


def test_gap_under_threshold_is_bridged() -> None:
    raise NotImplementedError


def test_bridging_never_crosses_footnote_or_furniture_segments() -> None:
    raise NotImplementedError


def test_snap_to_sentence_and_paragraph_boundaries() -> None:
    raise NotImplementedError


def test_ordering_position_within_doc_best_score_across_docs() -> None:
    raise NotImplementedError


def test_token_budget_counts_labels_and_drops_low_score_passages_whole() -> None:
    raise NotImplementedError


def test_label_template_renders_doc_pages_section() -> None:
    raise NotImplementedError


def test_discontinuity_marker_between_non_contiguous_passages() -> None:
    raise NotImplementedError


def test_canonical_hash_mismatch_raises() -> None:
    raise NotImplementedError
