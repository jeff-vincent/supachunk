"""Document store tests (spec section 7, M4): in-memory and SQLite parity."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M4 scaffold: document stores not implemented yet")


def test_put_get_round_trip_memory() -> None:
    raise NotImplementedError


def test_put_get_round_trip_sqlite(tmp_path) -> None:
    raise NotImplementedError


def test_get_by_hash() -> None:
    raise NotImplementedError


def test_missing_document_raises() -> None:
    raise NotImplementedError


def test_documents_are_immutable() -> None:
    """Re-putting a different document under the same hash must not mutate."""
    raise NotImplementedError
