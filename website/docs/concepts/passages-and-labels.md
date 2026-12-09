---
id: passages-and-labels
title: Passages & labels
sidebar_position: 5
---

# Passages & labels

## Passage

A **passage** is a stitched slice of canonical text from one document, produced at
query time by `stitch()`:

```python
passage.doc_id
passage.canonical_hash
passage.span  # the unioned, bridged, snapped span
passage.text  # canonical text sliced by that span
passage.label  # rendered source header
passage.pages  # every page the span touches
passage.section_path
passage.best_score  # best retrieval score among contributing chunks
passage.source_chunk_ids  # which chunks contributed
passage.render()  # label + text, ready to join into the prompt
```

Passages are *better than the chunks they came from*: overlaps are deduplicated, small
gaps are bridged with the real intervening text, and edges land on sentence boundaries.

## Labels

A **label** is a compact source header on a passage:

```text
[Doc A · p.4–5 · §2.3 Pricing]
```

Labels exist for the model, not for humans: with page and section markers in the
prompt, the model can attribute claims and keep passages from different documents
apart. Labels are rendered from a configurable template:

```python
Policy(label="[{doc} · p.{pages} · §{section}]")
```

| Placeholder | Renders as |
| --- | --- |
| `{doc}` | the `doc_id` |
| `{pages}` | page range, e.g. `4` or `4–6` |
| `{section}` | deepest shared section path |

Two things to keep in mind:

- **Labels consume budget.** `stitch()` counts label tokens inside the token budget, so
  templates should stay compact.
- **Say which page numbering you use.** `{pages}` renders PDF indexes unless printed
  labels are available; mixing them silently confuses attribution.

## Discontinuities

When one document contributes multiple non-contiguous passages, a configurable marker
(default `[...]`) separates them, so the model never mistakes a jump for continuous
text.

In v0.2, labels gain **stable short handles** (`[1]`, `[2]`) that persist per
conversation and resolve back to chunk IDs — the foundation for citation validation and
the `read_passage` tool. See the [roadmap](../roadmap.md).
