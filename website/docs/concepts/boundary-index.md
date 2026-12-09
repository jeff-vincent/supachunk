---
id: boundary-index
title: Boundary index
sidebar_position: 4
---

# Boundary index

The **boundary index** records where sentences, paragraphs and headings start in one
canonical text, plus the section tree — computed once at ingest from the canonical
string and the segment table.

```python
doc.boundary_index.sentence_starts  # sorted offsets
doc.boundary_index.paragraph_starts
doc.boundary_index.heading_starts
doc.boundary_index.section_tree  # nested SectionNodes from headings
```

## Why precompute boundaries?

`stitch()` must never emit a passage that starts mid-sentence. After unioning and
bridging retrieved spans, it **snaps each passage outward** to the nearest enclosing
sentence or paragraph boundary:

```python
snapped = doc.boundary_index.snap_to_sentence(span)  # never shrinks
snapped = doc.boundary_index.snap_to_paragraph(span)
```

Doing this at query time requires only a bisect into precomputed offsets — no sentence
segmentation in the hot path, no tokenizer, no model.

## The section tree

Heading segments induce a tree:

```text
1. Introduction          [0, 2480)
2. Pricing               [2480, 9200)
   2.1 Plans             [2610, 5100)
   2.2 Volume discounts  [5100, 9200)
```

`section_at(offset)` returns the deepest section containing an offset. This powers:

- `section_path` on chunks (via the segment table at ingest),
- the `§2.2 Volume discounts` part of passage labels,
- section-scoped expansion for the v0.2 passage resolver (`read_passage`).

## Determinism

Boundary detection uses conservative, deterministic rules over canonical text. The same
canonical text always yields the same boundary index — like everything at this layer,
it must be reproducible across re-ingests for stable behaviour.
