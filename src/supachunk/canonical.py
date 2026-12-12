"""Canonical text builder and segment table.

Spec sections 6 and 7 (P0). ``build_canonical`` takes per-page or per-item text
from a parser (Docling, PyMuPDF, MarkItDown, ...), cleans each item, concatenates
with fixed separators, and records the segment table. All spans index into the
resulting canonical string, which is stored once and keyed by ``canonical_hash``.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

from supachunk.cleaning import (
    Cleaner,
    CleaningProfile,
    CleaningReport,
    _dehyphenation_mode,
    build_hyphenation_vocabulary,
    default_cleaner,
)
from supachunk.ids import canonical_hash as _canonical_hash
from supachunk.ids import normalize_for_id
from supachunk.spans import Span

if TYPE_CHECKING:
    from supachunk.boundaries import BoundaryIndex

__all__ = [
    "DEFAULT_SEPARATOR",
    "FURNITURE_ITEM_TYPES",
    "BRIDGE_BLOCKING_ITEM_TYPES",
    "ItemType",
    "ParserItem",
    "Segment",
    "SegmentTable",
    "CanonicalDocument",
    "build_canonical",
    "document_to_record",
    "document_from_record",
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


FURNITURE_ITEM_TYPES = frozenset({ItemType.PAGE_HEADER, ItemType.PAGE_FOOTER, ItemType.PAGE_NUMBER})

#: Segment types that stitching never bridges across (furniture plus footnotes).
BRIDGE_BLOCKING_ITEM_TYPES = frozenset(FURNITURE_ITEM_TYPES | {ItemType.FOOTNOTE})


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

    def _starts(self) -> list[int]:
        return [s.span.start for s in self.segments]

    def segment_at(self, offset: int) -> Segment:
        """Segment containing ``offset``, found by bisect.

        Offsets that fall inside a separator (between segments) resolve to the
        nearest preceding segment.
        """
        if not self.segments:
            raise IndexError("empty segment table")
        idx = bisect_right(self._starts(), offset) - 1
        if idx < 0:
            return self.segments[0]
        return self.segments[idx]

    def segments_in(self, span: Span) -> Sequence[Segment]:
        """All segments a span touches, in order."""
        return [s for s in self.segments if s.span.overlaps(span)]

    def pages_in(self, span: Span) -> Sequence[int]:
        """Every page index a span touches (spec: cross-page chunks carry all)."""
        pages: list[int] = []
        for seg in self.segments_in(span):
            if seg.page_index is not None and seg.page_index not in pages:
                pages.append(seg.page_index)
        return pages

    def section_path_at(self, offset: int) -> tuple[str, ...]:
        return self.segment_at(offset).section_path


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


def _repeated_furniture_keys(
    items: Sequence[ParserItem], *, min_pages: int = 3, max_chars: int = 80
) -> set[str]:
    """Normalized texts that recur on ``min_pages`` or more distinct pages."""
    pages_by_text: dict[str, set[int | None]] = {}
    for item in items:
        if item.item_type is ItemType.HEADING:
            continue
        key = normalize_for_id(item.text)
        if not key or len(key) > max_chars:
            continue
        pages_by_text.setdefault(key, set()).add(item.page_index)
    return {key for key, pages in pages_by_text.items() if len(pages) >= min_pages}


def build_canonical(
    items: Iterable[ParserItem],
    *,
    cleaner: Cleaner | None = None,
    profile: CleaningProfile | None = None,
    separator: str = DEFAULT_SEPARATOR,
) -> CanonicalDocument:
    """Clean each item, concatenate with ``separator``, record the segment table.

    ``cleaner`` overrides the built-in default cleaner entirely (``profile`` is
    then ignored); ``profile`` configures the built-in one. Cleaning runs before
    concatenation so spans never need remapping. Also computes
    ``canonical_hash`` and the boundary index.

    When the built-in cleaner runs in conservative dehyphenation mode, the
    document's own vocabulary (built across all items before cleaning) decides
    which line-break hyphens join. Hyphens at an *item* boundary (an item
    ending with ``-`` followed by the next item, e.g. a page break mid-word)
    are never joined — spans never cross items — and are counted under
    ``dehyphenation.item_boundary_kept``.
    """
    from supachunk.boundaries import build_boundary_index

    item_list = list(items)
    report = CleaningReport()
    if cleaner is not None:
        active_cleaner = cleaner
    else:
        active_profile = profile if profile is not None else CleaningProfile()
        vocabulary = None
        if _dehyphenation_mode(active_profile, warn=False) == "conservative":
            vocabulary = build_hyphenation_vocabulary(item.text for item in item_list)
        active_cleaner = default_cleaner(profile, vocabulary=vocabulary)

    repeated: set[str] = set()
    if cleaner is None and profile is not None and profile.detect_repeated_headers_footers:
        repeated = _repeated_furniture_keys(item_list)

    parts: list[str] = []
    segments: list[Segment] = []
    offset = 0
    for item in item_list:
        if repeated and normalize_for_id(item.text) in repeated:
            report.record("profile.repeated_header_footer")
            continue
        cleaned = active_cleaner(item, report)
        if not cleaned:
            continue
        if parts:
            if parts[-1].endswith("-") and cleaned[:1].isalpha():
                report.record("dehyphenation.item_boundary_kept")
            offset += len(separator)
        span = Span(offset, offset + len(cleaned))
        segments.append(
            Segment(
                span=span,
                item_type=item.item_type,
                page_index=item.page_index,
                page_label=item.page_label,
                section_path=item.section_path,
            )
        )
        parts.append(cleaned)
        offset = span.end

    text = separator.join(parts)
    table = SegmentTable(tuple(segments))
    return CanonicalDocument(
        text=text,
        canonical_hash=_canonical_hash(text),
        segments=table,
        cleaning_report=report,
        boundary_index=build_boundary_index(text, table),
    )


def document_to_record(doc: CanonicalDocument) -> dict[str, Any]:
    """Serialize a document to a JSON/BSON-safe dict for persistent stores.

    The boundary index is not serialized; it is deterministic and rebuilt on
    load from the text and segment table.
    """
    return {
        "canonical_hash": doc.canonical_hash,
        "text": doc.text,
        "segments": [
            {
                "start": s.span.start,
                "end": s.span.end,
                "item_type": s.item_type.value,
                "page_index": s.page_index,
                "page_label": s.page_label,
                "section_path": list(s.section_path),
            }
            for s in doc.segments.segments
        ],
        "removals_by_rule": dict(doc.cleaning_report.removals_by_rule),
    }


def document_from_record(record: dict[str, Any]) -> CanonicalDocument:
    """Rebuild a document from :func:`document_to_record` output."""
    from supachunk.boundaries import build_boundary_index

    segments = tuple(
        Segment(
            span=Span(int(s["start"]), int(s["end"])),
            item_type=ItemType(s["item_type"]),
            page_index=s["page_index"],
            page_label=s["page_label"],
            section_path=tuple(s["section_path"]),
        )
        for s in record["segments"]
    )
    table = SegmentTable(segments)
    text = record["text"]
    return CanonicalDocument(
        text=text,
        canonical_hash=record["canonical_hash"],
        segments=table,
        cleaning_report=CleaningReport(dict(record.get("removals_by_rule", {}))),
        boundary_index=build_boundary_index(text, table),
    )
