"""Boundary index: sentence, paragraph and heading offsets plus the section tree.

Spec sections 6 and 7 (P0): computed once at ingest from canonical text and the
segment table; used by ``stitch()`` to snap passage edges outward to sentence
or paragraph boundaries. Detection is conservative and deterministic: the same
canonical text always yields the same index.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import TYPE_CHECKING

from supachunk.spans import Span

if TYPE_CHECKING:
    from supachunk.canonical import SegmentTable

__all__ = ["BoundaryIndex", "SectionNode", "build_boundary_index"]

# End-of-sentence punctuation, optional closing quotes/brackets, then whitespace
# followed by an uppercase letter, digit or opening quote/bracket.
_SENTENCE_BREAK = re.compile(r"[.!?][\"'\u201d\u2019)\]]*\s+(?=[\"'\u201c\u2018(\[]?[A-Z0-9])")


@dataclass(frozen=True, slots=True)
class SectionNode:
    """One node of the section tree derived from heading segments."""

    title: str
    span: Span
    depth: int
    children: tuple[SectionNode, ...] = ()


def _snap(span: Span, starts: tuple[int, ...], ends: tuple[int, ...], text_length: int) -> Span:
    """Expand ``span`` outward to the enclosing boundaries. Never shrinks."""
    idx = bisect_right(starts, span.start) - 1
    new_start = starts[idx] if idx >= 0 else 0
    jdx = bisect_left(ends, span.end)
    new_end = ends[jdx] if jdx < len(ends) else text_length
    return Span(min(new_start, span.start), max(new_end, span.end))


@dataclass(frozen=True, slots=True)
class BoundaryIndex:
    """Sorted boundary offsets into one canonical text.

    ``*_starts`` and ``*_ends`` are parallel: unit *i* spans
    ``[starts[i], ends[i])``.
    """

    sentence_starts: tuple[int, ...]
    sentence_ends: tuple[int, ...]
    paragraph_starts: tuple[int, ...]
    paragraph_ends: tuple[int, ...]
    heading_starts: tuple[int, ...]
    section_tree: tuple[SectionNode, ...]
    text_length: int

    def snap_to_sentence(self, span: Span) -> Span:
        """Expand ``span`` outward to the enclosing sentence boundaries."""
        return _snap(span, self.sentence_starts, self.sentence_ends, self.text_length)

    def snap_to_paragraph(self, span: Span) -> Span:
        """Expand ``span`` outward to the enclosing paragraph boundaries."""
        return _snap(span, self.paragraph_starts, self.paragraph_ends, self.text_length)

    def section_at(self, offset: int) -> SectionNode | None:
        """Deepest section containing ``offset``, if any."""
        deepest: SectionNode | None = None
        nodes = self.section_tree
        while nodes:
            found = None
            for node in nodes:
                if node.span.start <= offset < node.span.end:
                    found = node
                    break
            if found is None:
                break
            deepest = found
            nodes = found.children
        return deepest


def _sentence_bounds(text: str, para: Span) -> list[Span]:
    """Sentence spans inside one paragraph, whitespace-trimmed."""
    sentences: list[Span] = []
    start = para.start
    body = text[para.start : para.end]
    for match in _SENTENCE_BREAK.finditer(body):
        end = para.start + match.start() + 1  # include the punctuation mark
        if end > start:
            sentences.append(Span(start, end))
        start = para.start + match.end()
    if para.end > start:
        sentences.append(Span(start, para.end))
    return sentences


def build_boundary_index(text: str, segments: SegmentTable) -> BoundaryIndex:
    """Compute boundary offsets and the section tree for one canonical text.

    Paragraph boundaries are the segment boundaries: each parser item is one
    block of canonical text. Sentence boundaries are found inside each segment
    with a conservative punctuation rule.
    """
    from supachunk.canonical import ItemType

    paragraph_starts: list[int] = []
    paragraph_ends: list[int] = []
    sentence_starts: list[int] = []
    sentence_ends: list[int] = []
    heading_starts: list[int] = []

    for seg in segments.segments:
        paragraph_starts.append(seg.span.start)
        paragraph_ends.append(seg.span.end)
        if seg.item_type is ItemType.HEADING:
            heading_starts.append(seg.span.start)
        for sent in _sentence_bounds(text, seg.span):
            sentence_starts.append(sent.start)
            sentence_ends.append(sent.end)

    section_tree = _build_section_tree(text, segments)
    return BoundaryIndex(
        sentence_starts=tuple(sentence_starts),
        sentence_ends=tuple(sentence_ends),
        paragraph_starts=tuple(paragraph_starts),
        paragraph_ends=tuple(paragraph_ends),
        heading_starts=tuple(heading_starts),
        section_tree=section_tree,
        text_length=len(text),
    )


def _build_section_tree(text: str, segments: SegmentTable) -> tuple[SectionNode, ...]:
    """Nest heading segments by the depth of their section paths.

    A heading's section extends to the start of the next heading with equal or
    shallower depth, or to the end of the text.
    """
    from supachunk.canonical import ItemType

    headings = [s for s in segments.segments if s.item_type is ItemType.HEADING]
    if not headings:
        return ()

    nodes: list[tuple[int, SectionNode]] = []  # (depth, node), flat in order
    for i, seg in enumerate(headings):
        depth = max(len(seg.section_path), 1)
        end = len(text)
        for later in headings[i + 1 :]:
            if max(len(later.section_path), 1) <= depth:
                end = later.span.start
                break
        title = seg.span.slice(text)
        nodes.append((depth, SectionNode(title=title, span=Span(seg.span.start, end), depth=depth)))

    def nest(items: list[tuple[int, SectionNode]]) -> tuple[SectionNode, ...]:
        result: list[SectionNode] = []
        i = 0
        while i < len(items):
            depth, node = items[i]
            j = i + 1
            children: list[tuple[int, SectionNode]] = []
            while j < len(items) and items[j][0] > depth:
                children.append(items[j])
                j += 1
            result.append(
                SectionNode(
                    title=node.title,
                    span=node.span,
                    depth=node.depth,
                    children=nest(children),
                )
            )
            i = j
        return tuple(result)

    return nest(nodes)
