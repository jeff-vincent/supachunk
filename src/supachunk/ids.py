"""Deterministic, versioned chunk and document IDs.

Spec section 7 (P0): chunk IDs hash over normalized chunk text,
``canonical_hash`` and the schema version. The schema is versioned and guarded
by golden-vector tests (tests/golden/).
"""

from __future__ import annotations

__all__ = [
    "ID_SCHEMA_VERSION",
    "canonical_hash",
    "chunk_id",
    "normalize_for_id",
]

#: Bump when the ID recipe changes; golden vectors pin each version.
ID_SCHEMA_VERSION = 1


def canonical_hash(text: str) -> str:
    """Stable content hash of a document's canonical text."""
    raise NotImplementedError


def normalize_for_id(text: str) -> str:
    """Normalization applied to chunk text before hashing.

    Documented and frozen per schema version so IDs survive cosmetic
    whitespace differences but nothing else.
    """
    raise NotImplementedError


def chunk_id(
    chunk_text: str,
    doc_canonical_hash: str,
    *,
    schema_version: int = ID_SCHEMA_VERSION,
) -> str:
    """Deterministic chunk ID: hash(normalized text, canonical hash, schema version)."""
    raise NotImplementedError
