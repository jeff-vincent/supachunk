"""Boundary index: sentence, paragraph and heading offsets plus the section tree.

Spec sections 6 and 7 (P0): computed once at ingest from canonical text and the
segment table; used by ``stitch()`` to snap passage edges outward to sentence
or paragraph boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from supachunk.spans import Span

if TYPE_CHECKING:
    from supachunk.canonical import SegmentTable

__all__ = ["BoundaryIndex", "SectionNode", "build_boundary_index"]


@dataclass(frozen=True, slots=True)
class SectionNode:
    """One node of the section tree derived from heading segments."""

    title: str
    span: Span
    depth: int
    children: tuple[SectionNode, ...] = ()


@dataclass(frozen=True, slots=True)
class BoundaryIndex:
    """Sorted boundary offsets into one canonical text."""

    sentence_starts: tuple[int, ...]
    paragraph_starts: tuple[int, ...]
    heading_starts: tuple[int, ...]
    section_tree: tuple[SectionNode, ...]

    def snap_to_sentence(self, span: Span) -> Span:
        """Expand ``span`` outward to the enclosing sentence boundaries."""
        raise NotImplementedError

    def snap_to_paragraph(self, span: Span) -> Span:
        """Expand ``span`` outward to the enclosing paragraph boundaries."""
        raise NotImplementedError

    def section_at(self, offset: int) -> SectionNode | None:
        """Deepest section containing ``offset``, if any."""
        raise NotImplementedError


def build_boundary_index(text: str, segments: SegmentTable) -> BoundaryIndex:
    """Compute boundary offsets and the section tree for one canonical text."""
    raise NotImplementedError
