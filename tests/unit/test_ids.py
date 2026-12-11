"""Deterministic ID tests: golden vectors and schema versioning (spec section 10).

Golden vectors live in tests/golden/chunk_ids_v*.json — one file per schema
version, never edited after release. v2 added the occurrence ordinal so
repeated boilerplate chunks get distinct, edit-stable IDs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supachunk.ids import ID_SCHEMA_VERSION, canonical_hash, chunk_id, normalize_for_id

GOLDEN_DIR = Path(__file__).parent.parent / "golden"


def test_current_schema_version_has_golden_vectors() -> None:
    data = json.loads((GOLDEN_DIR / f"chunk_ids_v{ID_SCHEMA_VERSION}.json").read_text("utf-8"))
    assert data["schema_version"] == ID_SCHEMA_VERSION
    assert data["vectors"], "golden vectors must not be empty"


@pytest.mark.parametrize("version", [1, 2])
def test_chunk_ids_match_golden_vectors(version: int) -> None:
    data = json.loads((GOLDEN_DIR / f"chunk_ids_v{version}.json").read_text("utf-8"))
    for vector in data["vectors"]:
        got = chunk_id(
            vector["chunk_text"],
            vector["canonical_hash"],
            occurrence=vector.get("occurrence", 0),
            schema_version=version,
        )
        assert got == vector["expected_chunk_id"], (version, vector["chunk_text"])


def test_occurrence_ordinal_distinguishes_identical_text() -> None:
    doc_hash = canonical_hash("doc")
    assert chunk_id("same text", doc_hash, occurrence=0) != chunk_id(
        "same text", doc_hash, occurrence=1
    )
    with pytest.raises(ValueError):
        chunk_id("x", doc_hash, occurrence=-1)


def test_id_stable_across_cosmetic_whitespace() -> None:
    doc_hash = canonical_hash("doc")
    assert chunk_id("some  spaced\n text", doc_hash) == chunk_id("some spaced text ", doc_hash)
    assert chunk_id("some spaced text", doc_hash) != chunk_id("some spaced texts", doc_hash)


def test_id_changes_with_canonical_hash_and_schema_version() -> None:
    assert chunk_id("text", canonical_hash("a")) != chunk_id("text", canonical_hash("b"))
    assert chunk_id("text", canonical_hash("a"), schema_version=1) != chunk_id(
        "text", canonical_hash("a"), schema_version=2
    )
    with pytest.raises(ValueError):
        chunk_id("text", canonical_hash("a"), schema_version=999)


def test_normalize_for_id_contract() -> None:
    assert normalize_for_id("  a\t b\n\nc ") == "a b c"
    assert normalize_for_id(normalize_for_id("x  y")) == normalize_for_id("x  y")


def test_canonical_hash_is_content_only() -> None:
    assert canonical_hash("same") == canonical_hash("same")
    assert canonical_hash("same") != canonical_hash("different")
