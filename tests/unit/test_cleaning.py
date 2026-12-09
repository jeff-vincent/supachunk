"""Default cleaner tests (spec section 10).

Cleaner rules are tested for idempotence and for never removing items the
parser typed as body text.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M1 scaffold: default_cleaner not implemented yet")


def test_cleaner_is_idempotent() -> None:
    raise NotImplementedError


def test_never_removes_parser_typed_body_text() -> None:
    raise NotImplementedError


def test_removes_parser_typed_furniture(parser_items) -> None:
    """Page header, page footer and page number items are dropped by default."""
    raise NotImplementedError


def test_dehyphenates_line_broken_words(parser_items) -> None:
    """'dis-\\ncounts' -> 'discounts'."""
    raise NotImplementedError


def test_removes_cid_artifacts_and_zero_width_chars() -> None:
    raise NotImplementedError


def test_inference_rules_are_off_by_default() -> None:
    """Repeated header/footer, ToC and boilerplate detection are opt-in."""
    raise NotImplementedError


def test_cleaning_report_counts_removals_per_rule(parser_items) -> None:
    raise NotImplementedError
