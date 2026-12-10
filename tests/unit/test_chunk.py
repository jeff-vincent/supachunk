"""Chunk type and payload round-trip tests (spec section 7, M2)."""

from __future__ import annotations

import json

import pytest

from supachunk import Chunk, PayloadError, Span


def make_chunk(**overrides: object) -> Chunk:
    base: dict = {
        "chunk_id": "cid",
        "doc_id": "doc-1",
        "canonical_hash": "hash",
        "span": Span(10, 25),
        "embed_text": "Section > some text",
        "display_text": "some text",
        "pages": (4, 5),
        "page_labels": ("5", "6"),
        "section_path": ("2. Pricing",),
        "alignment_confidence": 0.95,
        "flags": frozenset({"tiny"}),
        "metadata": {"source": "unit-test"},
    }
    base.update(overrides)
    return Chunk(**base)


def test_payload_round_trip() -> None:
    chunk = make_chunk()
    assert Chunk.from_payload(chunk.to_payload()) == chunk


def test_payload_is_json_safe_and_flat() -> None:
    payload = make_chunk().to_payload()
    restored = json.loads(json.dumps(payload))
    assert Chunk.from_payload(restored) == make_chunk()
    assert payload["span_start"] == 10 and payload["span_end"] == 25
    assert payload["payload_schema_version"] == 1


def test_from_payload_ignores_vector_store_extras() -> None:
    payload = make_chunk().to_payload()
    payload.update({"_id": "mongo-id", "score": 0.87, "embedding": [0.1, 0.2]})
    assert Chunk.from_payload(payload) == make_chunk()


def test_from_payload_rejects_missing_fields() -> None:
    payload = make_chunk().to_payload()
    payload.pop("canonical_hash")
    with pytest.raises(PayloadError):
        Chunk.from_payload(payload)


def test_from_payload_rejects_invalid_span() -> None:
    payload = make_chunk().to_payload()
    payload["span_end"] = 3  # before span_start
    with pytest.raises(PayloadError):
        Chunk.from_payload(payload)


def test_from_payload_rejects_non_string_required_field() -> None:
    payload = make_chunk().to_payload()
    payload["doc_id"] = 42
    with pytest.raises(PayloadError):
        Chunk.from_payload(payload)
