"""Deterministic ID tests: golden vectors and schema versioning (spec section 10).

Golden vectors live in tests/golden/chunk_ids_v1.json. They pin the ID recipe:
if an implementation change alters any golden ID, that is a schema break and
ID_SCHEMA_VERSION must be bumped with a new golden file instead.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supachunk.ids import ID_SCHEMA_VERSION, canonical_hash, chunk_id, normalize_for_id

GOLDEN = Path(__file__).parent.parent / "golden" / "chunk_ids_v1.json"


def test_golden_file_matches_current_schema_version() -> None:
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert data["schema_version"] == ID_SCHEMA_VERSION
    assert data["vectors"], "golden vectors must not be empty"


def test_chunk_ids_match_golden_vectors() -> None:
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for vector in data["vectors"]:
        assert (
            chunk_id(vector["chunk_text"], vector["canonical_hash"]) == vector["expected_chunk_id"]
        ), f"golden vector broken for {vector['chunk_text']!r}"


def test_id_stable_across_cosmetic_whitespace() -> None:
    doc_hash = canonical_hash("doc")
    assert chunk_id("some  spaced\n text", doc_hash) == chunk_id("some spaced text ", doc_hash)
    assert chunk_id("some spaced text", doc_hash) != chunk_id("some spaced texts", doc_hash)


def test_id_changes_with_canonical_hash_and_schema_version() -> None:
    assert chunk_id("text", canonical_hash("a")) != chunk_id("text", canonical_hash("b"))
    with pytest.raises(ValueError):
        chunk_id("text", canonical_hash("a"), schema_version=999)


def test_normalize_for_id_contract() -> None:
    assert normalize_for_id("  a\t b\n\nc ") == "a b c"
    assert normalize_for_id(normalize_for_id("x  y")) == normalize_for_id("x  y")


def test_canonical_hash_is_content_only() -> None:
    assert canonical_hash("same") == canonical_hash("same")
    assert canonical_hash("same") != canonical_hash("different")
