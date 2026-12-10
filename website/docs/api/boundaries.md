---
id: boundaries
title: supachunk.boundaries
sidebar_position: 6
---

# `supachunk.boundaries`

Sentence, paragraph and heading offsets plus the section tree. Computed once at ingest;
used by `stitch()` for boundary snapping.

## `BoundaryIndex`

```python
@dataclass(frozen=True)
class BoundaryIndex:
    sentence_starts: tuple[int, ...]    # sorted offsets; parallel to sentence_ends
    sentence_ends: tuple[int, ...]
    paragraph_starts: tuple[int, ...]   # parallel to paragraph_ends
    paragraph_ends: tuple[int, ...]
    heading_starts: tuple[int, ...]
    section_tree: tuple[SectionNode, ...]
    text_length: int

    def snap_to_sentence(self, span: Span) -> Span    # expands outward only
    def snap_to_paragraph(self, span: Span) -> Span
    def section_at(self, offset: int) -> SectionNode | None
```

Snapping never shrinks a span. `section_at` returns the deepest section containing the
offset.

## `SectionNode`

```python
@dataclass(frozen=True)
class SectionNode:
    title: str
    span: Span
    depth: int
    children: tuple[SectionNode, ...]
```

## `build_boundary_index`

```python
def build_boundary_index(text: str, segments: SegmentTable) -> BoundaryIndex
```

Called by `build_canonical`; exposed for stores that persist and rebuild documents.
Deterministic: the same canonical text always yields the same index.
