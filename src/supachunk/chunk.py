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

from supachunk.errors import PayloadError
from supachunk.spans import Span

__all__ = ["Chunk", "PAYLOAD_SCHEMA_VERSION"]

#: Version written into payloads so stored chunks can be migrated.
PAYLOAD_SCHEMA_VERSION = 1

_REQUIRED_STR_FIELDS = ("chunk_id", "doc_id", "canonical_hash", "embed_text", "display_text")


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

        Key layout is documented for Qdrant (payload), pgvector (jsonb column),
        Chroma (metadata) and MongoDB (document fields).
        """
        return {
            "payload_schema_version": PAYLOAD_SCHEMA_VERSION,
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "canonical_hash": self.canonical_hash,
            "span_start": self.span.start,
            "span_end": self.span.end,
            "embed_text": self.embed_text,
            "display_text": self.display_text,
            "pages": list(self.pages),
            "page_labels": list(self.page_labels),
            "section_path": list(self.section_path),
            "alignment_confidence": self.alignment_confidence,
            "flags": sorted(self.flags),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> Chunk:
        """Rebuild a Chunk from :meth:`to_payload` output.

        Unknown keys (e.g. ``score``, ``embedding``, ``_id``) are ignored, so
        vector-store hits can be passed in directly. Raises
        :class:`supachunk.errors.PayloadError` on missing or invalid fields.
        """
        try:
            for name in _REQUIRED_STR_FIELDS:
                if not isinstance(payload[name], str):
                    raise PayloadError(f"payload field {name!r} must be a string")
            span = Span(int(payload["span_start"]), int(payload["span_end"]))
            return cls(
                chunk_id=payload["chunk_id"],
                doc_id=payload["doc_id"],
                canonical_hash=payload["canonical_hash"],
                span=span,
                embed_text=payload["embed_text"],
                display_text=payload["display_text"],
                pages=tuple(int(p) for p in payload.get("pages", ())),
                page_labels=tuple(str(p) for p in payload.get("page_labels", ())),
                section_path=tuple(str(s) for s in payload.get("section_path", ())),
                alignment_confidence=float(payload.get("alignment_confidence", 1.0)),
                flags=frozenset(str(f) for f in payload.get("flags", ())),
                metadata=dict(payload.get("metadata", {})),
            )
        except PayloadError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise PayloadError(f"invalid chunk payload: {exc!r}") from exc
