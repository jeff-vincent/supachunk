---
id: spans-and-segments
title: Spans & the segment table
sidebar_position: 2
---

# Spans & the segment table

## Span

A **span** is a half-open interval `[start, end)` into one canonical text:

```python
from supachunk import Span

span = Span(start=120, end=180)
doc.text[span.start : span.end]  # exactly the spanned text
```

Half-open intervals make adjacency unambiguous: `[0, 10)` and `[10, 20)` touch without
overlapping, and lengths are simply `end - start`. Spans support the arithmetic that
powers stitching:

| Operation | Meaning |
| --- | --- |
| `a.overlaps(b)` | the intervals intersect |
| `a.touches(b)` | overlap **or** exact adjacency |
| `a.union(b)` | smallest span covering both (requires `touches`) |
| `a.gap_to(b)` | characters between them (0 when touching) |

Every chunk records a span. Every passage is a span. Gap bridging, boundary snapping,
deduplication and ordering are all span arithmetic — no retrieval round-trips, no
string searching at query time.

## The segment table

The **segment table** is built while concatenating canonical text: ordered,
non-overlapping ranges, each tagged with provenance.

```python
from supachunk import Segment, SegmentTable

segment.span  # where this item landed in canonical text
segment.item_type  # paragraph | heading | table | footnote | caption | ...
segment.page_index  # zero-based PDF page index
segment.page_label  # printed page label, when the parser supplies it
segment.section_path  # heading breadcrumb, outermost first
```

### Lookups are bisect, not geometry

Because segments are ordered and non-overlapping, provenance questions are binary
searches:

```python
doc.segments.segment_at(offset)  # which segment contains this offset?
doc.segments.segments_in(span)  # every segment a span touches
doc.segments.pages_in(span)  # every page a span touches
doc.segments.section_path_at(offset)  # breadcrumb at this offset
```

A chunk that crosses a page break carries **every** page it touches — this is how
supachunk provides splitter-agnostic page provenance without storing bounding boxes or
re-running layout analysis.

### PDF index vs printed label

Page records carry both the zero-based PDF index and the printed label ("iv", "317",
"A-2") when the parser supplies it. Label templates must state which they use; real
documents disagree about page numbers constantly.
