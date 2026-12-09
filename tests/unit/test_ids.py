"""Deterministic ID tests: golden vectors and schema versioning (spec section 10).

Golden vectors live in tests/golden/chunk_ids_v1.json. They pin the ID recipe:
if an implementation change alters any golden ID, that is a schema break and
ID_SCHEMA_VERSION must be bumped with a new golden file instead.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from supachunk.ids import ID_SCHEMA_VERSION

GOLDEN = Path(__file__).parent.parent / "golden" / "chunk_ids_v1.json"


def test_golden_file_matches_current_schema_version() -> None:
    data = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert data["schema_version"] == ID_SCHEMA_VERSION


@pytest.mark.skip(reason="M2 scaffold: chunk_id not implemented yet; golden vectors pending")
def test_chunk_ids_match_golden_vectors() -> None:
    raise NotImplementedError


@pytest.mark.skip(reason="M2 scaffold: chunk_id not implemented yet")
def test_id_stable_across_cosmetic_whitespace() -> None:
    raise NotImplementedError


@pytest.mark.skip(reason="M2 scaffold: chunk_id not implemented yet")
def test_id_changes_with_canonical_hash_and_schema_version() -> None:
    raise NotImplementedError
