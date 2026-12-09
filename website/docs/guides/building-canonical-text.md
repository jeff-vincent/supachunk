---
id: building-canonical-text
title: Building canonical text
sidebar_position: 1
---

# Building canonical text

`build_canonical` turns parser output into a `CanonicalDocument`.

## Shaping parser output into items

Each `ParserItem` is one per-page or per-item text unit:

```python
from supachunk import ItemType, ParserItem

ParserItem(
    text="Discounts apply from 1M tokens per month.",
    item_type=ItemType.PARAGRAPH,  # default
    page_index=5,  # zero-based PDF index
    page_label="6",  # printed label, if the parser knows it
    section_path=("2. Pricing", "2.2 Volume discounts"),
)
```

Available item types:

| Type | Treated as |
| --- | --- |
| `PARAGRAPH`, `HEADING`, `TABLE`, `CAPTION` | body content |
| `FOOTNOTE` | body content, but stitching never bridges across it |
| `PAGE_HEADER`, `PAGE_FOOTER`, `PAGE_NUMBER` | furniture — removed by the default cleaner |

Supply the most accurate item types your parser can produce. supachunk trusts parser
types; it does not guess (inference-based cleanup is strictly
[opt-in](./cleaning.md#opt-in-profiles)).

### From Docling

Docling items map naturally: its labels (`section_header`, `paragraph`, `table`,
`footnote`, `page_header`...) correspond to `ItemType` values, and its provenance
carries page numbers.

### From PyMuPDF / page-level parsers

If your parser only produces per-page text, emit one `PARAGRAPH` item per page with
`page_index` set. You lose section paths (labels degrade gracefully) but keep exact
spans and page provenance.

## Building

```python
from supachunk import build_canonical

doc = build_canonical(items)
# or with options:
doc = build_canonical(
    items,
    profile=CleaningProfile(detect_repeated_headers_footers=True),  # opt-in rules
    separator="\n\n",  # default
)
```

The builder:

1. **Cleans each item** with the default cleaner (or yours — see
   [Cleaning](./cleaning.md)). Cleaning happens *before* concatenation, so spans never
   need remapping.
2. **Concatenates** cleaned items with the fixed separator.
3. **Records the segment table** — one segment per surviving item, tagged with page,
   section path and item type.
4. **Computes** `canonical_hash`, the boundary index and a cleaning report.

## Invariants you can rely on

- Every segment's span slices back to exactly that item's cleaned text.
- Segments are ordered and non-overlapping.
- The same items always produce the same `canonical_hash`.
- Items the parser typed as body text are **never** removed.

## Storing the result

```python
store.put("doc-1", doc)
```

Documents are immutable: a changed source document yields a new `canonical_hash` and is
a *new document*. Chunks from the old version fail loudly at stitch time rather than
silently mixing versions. See [Document stores](./document-stores.md).
