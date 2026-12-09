"""The Chunk type and vector-DB payload helpers.

Spec sections 6 and 7 (P0). A chunk separates ``embed_text`` (what the embedder
sees) from ``display_text`` (what goes into the LLM prompt), and carries its
exact position in canonical text plus provenance. ``to_payload`` /
``from_payload`` round-trip through plain dicts, with documented mappings for
Qdrant, pgvector, Chroma and MongoDB Atlas Vector Search.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from supachunk.spans import Span

__all__ = ["Chunk", "PAYLOAD_SCHEMA_VERSION"]

#: Version written into payloads so stored chunks can be migrated.
PAYLOAD_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class Chunk:
    """One chunk with stable identity and exact canonical-text position."""

    chunk_id: str
    doc_id: str
    canonical_hash: str
    span: Span
    embed_text: str
    display_text: str
    pages: tuple[int, ...] = ()
    page_labels: tuple[str, ...] = ()
    section_path: tuple[str, ...] = ()
    alignment_confidence: float = 1.0
    flags: frozenset[str] = frozenset()
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        """Flat, JSON-safe dict for a vector-DB payload.

        Key layout is documented for Qdrant (payload), pgvector (jsonb column)
        and Chroma (metadata, scalars only).
        """
        raise NotImplementedError

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> Chunk:
        """Rebuild a Chunk from :meth:`to_payload` output.

        Raises :class:`supachunk.errors.PayloadError` on missing or invalid fields.
        """
        raise NotImplementedError
