"""Chunk type and payload round-trip tests (spec section 7, M2)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="M2 scaffold: Chunk payload helpers not implemented yet")


def test_payload_round_trip() -> None:
    """from_payload(to_payload(c)) == c."""
    raise NotImplementedError


def test_payload_is_json_safe() -> None:
    raise NotImplementedError


def test_from_payload_rejects_missing_fields() -> None:
    raise NotImplementedError


def test_chroma_mapping_uses_scalars_only() -> None:
    """Chroma metadata forbids nested values; the documented mapping flattens."""
    raise NotImplementedError
