"""Deterministic, versioned chunk and document IDs.

Spec section 7 (P0): chunk IDs hash over normalized chunk text,
``canonical_hash`` and the schema version. The schema is versioned and guarded
by golden-vector tests (tests/golden/).
"""

from __future__ import annotations

import hashlib
import re

__all__ = [
    "ID_SCHEMA_VERSION",
    "canonical_hash",
    "chunk_id",
    "normalize_for_id",
]

#: Bump when the ID recipe changes; golden vectors pin each version.
ID_SCHEMA_VERSION = 1

_WHITESPACE_RUN = re.compile(r"\s+")


def canonical_hash(text: str) -> str:
    """Stable content hash of a document's canonical text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_for_id(text: str) -> str:
    """Normalization applied to chunk text before hashing.

    Schema version 1: collapse every whitespace run to a single space and
    strip leading/trailing whitespace. IDs survive cosmetic whitespace
    differences but nothing else. Frozen per schema version.
    """
    return _WHITESPACE_RUN.sub(" ", text).strip()


def chunk_id(
    chunk_text: str,
    doc_canonical_hash: str,
    *,
    schema_version: int = ID_SCHEMA_VERSION,
) -> str:
    """Deterministic chunk ID: hash(normalized text, canonical hash, schema version)."""
    if schema_version != 1:
        raise ValueError(f"unknown ID schema version: {schema_version}")
    payload = "\x00".join(
        ("supachunk-id", str(schema_version), doc_canonical_hash, normalize_for_id(chunk_text))
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
