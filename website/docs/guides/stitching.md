---
id: stitching
title: Stitching
sidebar_position: 7
---

# Stitching

`stitch()` is the query-time half of supachunk: retrieved chunks with scores go in;
clean, ordered, budgeted, labelled passages come out. No LLM calls, no second vector
query, no full-document prompting.

```python
from supachunk import Policy, stitch

policy = Policy(gap=200, budget_tokens=2000, label="[{doc} · p.{pages} · §{section}]")
passages = stitch(scored_hits, store, policy)
context = "\n\n".join(p.render() for p in passages)
```

`scored_hits` is a sequence of `ScoredChunk` or `(Chunk, score)` tuples; `store` is any
[document store](./document-stores.md).

## The pipeline

### 1. Group and union

Hits are grouped by `(doc_id, canonical_hash)`. Within each document, overlapping and
adjacent spans are unioned — overlap-chunking strategies deduplicate for free here.
Mismatched hashes raise `CanonicalHashMismatchError` immediately.

### 2. Bridge gaps

Two retrieved spans separated by fewer than `gap` characters are merged, pulling the
*real intervening text* from canonical text:

```text
retrieved:  [..... span A .....]      gap=120      [..... span B .....]
stitched:   [..... span A ..... bridged text ..... span B .....]
```

Guardrails:

- total bridged characters per passage are capped (`max_bridged_per_passage`),
- bridging **never crosses footnote or page header/footer segments** — a footnote
  between two paragraphs doesn't get spliced into flowing text.

### 3. Snap to boundaries

Each passage expands outward to the nearest sentence or paragraph boundary
(`snap="sentence" | "paragraph" | "none"`), using the precomputed
[boundary index](../concepts/boundary-index.md). Passages never start or end
mid-sentence.

### 4. Order

- **Within a document:** by position — the model reads passages in document order.
- **Across documents:** by best score — the most relevant document's passages first.

### 5. Budget

Token budget enforcement (`budget_tokens`) counts **labels included** and drops *whole
passages* from the low-score end — never truncating a passage mid-way, which would
reintroduce exactly the fragment problem stitching exists to fix.

By default tokens are estimated with a documented heuristic (`ceil(len/4)` —
roughly four characters per token); pass `token_counter` to count with your
model's real tokenizer. Embed-model profiles (v0.2) make this automatic.

### 6. Render

Each passage renders with its [label](../concepts/passages-and-labels.md), optional
inline page markers at page breaks (`inline_page_markers=True`), and a discontinuity
marker (default `[...]`) between non-contiguous passages of one document.

## Policy reference

| Field | Default | Meaning |
| --- | --- | --- |
| `gap` | `200` | max characters bridged between spans |
| `max_bridged_per_passage` | `1000` | cap on total bridged characters per passage |
| `snap` | `"sentence"` | boundary snapping mode |
| `budget_tokens` | `2000` | context budget, labels included |
| `label` | `"[{doc} · p.{pages} · §{section}]"` | label template |
| `inline_page_markers` | `False` | mark page breaks inside passages |
| `discontinuity_marker` | `"[...]"` | separator for non-contiguous passages |
| `relative_score_floor` | `None` | drop hits scoring below `floor × best hit score` |
| `max_passages_per_doc` | `None` | keep only the best-scored N passages per document |
| `expand_to_budget` | `False` | grow passages paragraph-wise into unused budget |
| `token_counter` | `None` | custom token counting callable |

### Passage admission

Snapping and bridging complete sentences for *wrong-document* hits too,
which can surface competing values that cut fragments would have hidden
(benchmarked: confusion 56% vs a naive baseline's 38%). The two admission
knobs trade recall for attribution precision; on the benchmark corpus a
relative floor of 0.95 cut confusion to 28% while keeping containment within
two points. Score distributions are embedding-model-dependent — sweep on
your own corpus before fixing a floor.

### Budget utilization

Whole-passage dropping can leave budget unused. With
`Policy(expand_to_budget=True)`, stitch grows the surviving passages outward
one paragraph at a time — best-scored passage first, preferring the
following paragraph, never crossing footnotes or furniture, never
overlapping a sibling passage — until the budget is spent or nothing can
grow. Growth is deterministic and whole-paragraph, so expanded passages
remain exact canonical slices.

## Tuning tips

- Start with conservative `gap` values; large gaps splice in loosely related text.
  Per-corpus tuning matters, and explain mode (v0.2) will show exactly why each chunk
  was included or bridged.
- Compact label templates: labels are counted against the budget.
- If your corpus is footnote-heavy, ensure the parser types footnotes — that's what
  keeps them out of bridges.
