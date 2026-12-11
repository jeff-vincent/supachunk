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
#: v1: hash(normalized text, canonical hash). v2 adds the occurrence ordinal
#: among identical normalized texts within one document, so repeated
#: boilerplate chunks get distinct IDs that stay stable under edits elsewhere.
ID_SCHEMA_VERSION = 2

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
    occurrence: int = 0,
    schema_version: int = ID_SCHEMA_VERSION,
) -> str:
    """Deterministic chunk ID.

    ``occurrence`` is the 0-based ordinal of this chunk among chunks with
    identical normalized text in the same document, in span order. It keeps
    repeated boilerplate chunks distinct: without it, payload upserts keyed
    by chunk_id silently collapse duplicates and stitch() loses locations.
    Because the ordinal only counts *identical* chunks, it is stable under
    edits anywhere else in the document.

    Schema version 1 (legacy) ignores ``occurrence``.
    """
    if schema_version == 1:
        payload = "\x00".join(
            ("supachunk-id", "1", doc_canonical_hash, normalize_for_id(chunk_text))
        )
    elif schema_version == 2:
        if occurrence < 0:
            raise ValueError(f"occurrence must be >= 0, got {occurrence}")
        payload = "\x00".join(
            (
                "supachunk-id",
                "2",
                doc_canonical_hash,
                str(occurrence),
                normalize_for_id(chunk_text),
            )
        )
    else:
        raise ValueError(f"unknown ID schema version: {schema_version}")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
