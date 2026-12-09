"""Chonkie adapter round-trip tests."""

from __future__ import annotations

import pytest

chonkie = pytest.importorskip("chonkie", reason="requires supachunk[chonkie]")

pytestmark = pytest.mark.skip(reason="M3 scaffold: Chonkie adapter not implemented yet")


def test_round_trip_chonkie(parser_items) -> None:
    raise NotImplementedError


def test_trusts_and_verifies_native_indices(parser_items) -> None:
    raise NotImplementedError
