"""Canonical text builder and segment table.

Spec sections 6 and 7 (P0). ``build_canonical`` takes per-page or per-item text
from a parser (Docling, PyMuPDF, MarkItDown, ...), cleans each item, concatenates
with fixed separators, and records the segment table. All spans index into the
resulting canonical string, which is stored once and keyed by ``canonical_hash``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from supachunk.spans import Span

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from supachunk.boundaries import BoundaryIndex
    from supachunk.cleaning import Cleaner, CleaningProfile, CleaningReport

__all__ = [
    "DEFAULT_SEPARATOR",
    "ItemType",
    "ParserItem",
    "Segment",
    "SegmentTable",
    "CanonicalDocument",
    "build_canonical",
]

DEFAULT_SEPARATOR = "\n\n"


class ItemType(str, Enum):
    """Parser item types (spec section 6, "Segment table")."""

    PARAGRAPH = "paragraph"
    HEADING = "heading"
    TABLE = "table"
    FOOTNOTE = "footnote"
    CAPTION = "caption"
    # Furniture types removed by the default cleaner:
    PAGE_HEADER = "page_header"
    PAGE_FOOTER = "page_footer"
    PAGE_NUMBER = "page_number"


@dataclass(frozen=True, slots=True)
class ParserItem:
    """One per-page or per-item text unit emitted by a parser.

    ``page_index`` is the zero-based PDF page index; ``page_label`` is the
    printed page label when the parser supplies one (spec: both are carried).
    ``section_path`` is the heading breadcrumb, outermost first.
    """

    text: str
    item_type: ItemType = ItemType.PARAGRAPH
    page_index: int | None = None
    page_label: str | None = None
    section_path: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Segment:
    """An ordered range of canonical text tagged with provenance.

    Built while concatenating; pages and section paths for chunks are later
    resolved against these ranges by bisect.
    """

    span: Span
    item_type: ItemType
    page_index: int | None
    page_label: str | None
    section_path: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SegmentTable:
    """Ordered, non-overlapping segments covering the canonical text."""

    segments: tuple[Segment, ...]

    def segment_at(self, offset: int) -> Segment:
        """Segment containing ``offset``, found by bisect."""
        raise NotImplementedError

    def segments_in(self, span: Span) -> Sequence[Segment]:
        """All segments a span touches, in order."""
        raise NotImplementedError

    def pages_in(self, span: Span) -> Sequence[int]:
        """Every page index a span touches (spec: cross-page chunks carry all)."""
        raise NotImplementedError

    def section_path_at(self, offset: int) -> tuple[str, ...]:
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class CanonicalDocument:
    """One document's canonical text plus everything derived at ingest.

    Immutable (spec section 7, "Document store"). ``canonical_hash`` keys the
    document store and is embedded in chunk payloads for the resolve-time
    hash check.
    """

    text: str
    canonical_hash: str
    segments: SegmentTable
    cleaning_report: CleaningReport
    boundary_index: BoundaryIndex | None = field(default=None, compare=False)


def build_canonical(
    items: Iterable[ParserItem],
    *,
    cleaner: Cleaner | None = None,
    profile: CleaningProfile | None = None,
    separator: str = DEFAULT_SEPARATOR,
) -> CanonicalDocument:
    """Clean each item, concatenate with ``separator``, record the segment table.

    ``cleaner`` overrides the built-in default cleaner; ``profile`` configures
    the built-in one. Cleaning runs before concatenation so spans never need
    remapping. Also computes ``canonical_hash`` and the boundary index.
    """
    raise NotImplementedError
