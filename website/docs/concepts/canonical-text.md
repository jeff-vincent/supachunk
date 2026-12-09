---
id: canonical-text
title: Canonical text
sidebar_position: 1
---

# Canonical text

**Canonical text** is one string per document, built by cleaning each parser page or
item and concatenating with fixed separators. It is the single source of truth that
every span indexes into, stored once and keyed by `canonical_hash`.

```python
doc = build_canonical(items)
doc.text  # the canonical string
doc.canonical_hash  # stable content hash, keys the document store
doc.segments  # the segment table (provenance)
doc.cleaning_report  # what cleaning removed, per rule
```

## Why one canonical string?

Most RAG pipelines have *many* versions of a document's text floating around: the
parser's raw output, the cleaned version, the chunked strings, whatever ended up in
vector-DB payloads. None of them agree on offsets, so nothing positional can be done
downstream.

supachunk collapses this to one authority:

- **Cleaning runs per item, before concatenation** — so cleaned text is the only text
  that ever gets offsets, and spans never need remapping.
- **Chunks are (usually) verbatim slices** — `doc.text[chunk.span.start:chunk.span.end]`
  reproduces the chunk.
- **Query-time context is sliced from it** — the LLM can never see text that cleaning
  removed, because removed text simply isn't in the canonical string.

## Immutability and `canonical_hash`

Canonical documents are **immutable**. If the source document changes, re-ingesting
produces a different `canonical_hash` — a different document as far as supachunk is
concerned.

This buys two guarantees:

1. **Indefinite caching.** A query-time fetch by `canonical_hash` can be cached forever.
2. **Staleness detection.** Every chunk payload carries the `canonical_hash` it was cut
   from. At stitch time, a mismatch against the stored document raises
   `CanonicalHashMismatchError` instead of silently assembling context from the wrong
   version.

## What goes in, what comes out

| Input | Output |
| --- | --- |
| `ParserItem`s: text + item type + page index/label + section path | `CanonicalDocument` |
| optional cleaning callable or `CleaningProfile` | `text`, `canonical_hash` |
| optional separator (default `"\n\n"`) | `SegmentTable`, `CleaningReport`, `BoundaryIndex` |

See [Building canonical text](../guides/building-canonical-text.md) for the practical
guide.
