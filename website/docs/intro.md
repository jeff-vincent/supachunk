---
id: intro
title: Introduction
slug: /
sidebar_position: 1
---

# supachunk

**Span-tracked RAG preprocessing.** supachunk sits between a parser or splitter and a
vector store (ingest), and between the vector store and the LLM prompt (context
assembly). It gives every chunk a stable identity and an exact position in one
canonical text, then uses position to assemble clean, ordered, budgeted context with
page and section labels — deterministically, with no LLM calls and zero required
dependencies.

:::info Status
v0.1 is feature-complete: canonical builder, cleaning, alignment,
deterministic IDs, all three splitter adapters (semchunk, Chonkie,
LangChain), all six document stores (memory, SQLite, MongoDB, pgvector,
Qdrant, Chroma) and `stitch()`. See the [roadmap](./roadmap.md) for v0.2.
:::

## The thesis: spans are the spine

Once every chunk records *where it sits* in the canonical text and *which page and
section it came from*, everything else follows cheaply and deterministically:

- **Stitching** — retrieved fragments merge back into coherent passages by position
  arithmetic, with no second vector query and no full-document prompting.
- **Labelling** — page and section labels come from the segment table, not layout
  geometry: `[Doc A · p.4–5 · §2.3 Pricing]`.
- **Stable IDs** — chunk identity survives re-ingests because it hashes content, not
  position in a list.
- **Lint** (v0.2) — mid-sentence starts, tiny chunks and split tables are detectable because
  boundaries are known.

## The problems it solves

| Problem | What supachunk does |
| --- | --- |
| Chunkers discard position | Every chunk carries an exact span in one canonical text |
| Retrieval returns fragments | `stitch()` merges, bridges and snaps spans into clean passages |
| Context carries no source labels | Passages render with compact page/section labels |
| Embed text and LLM text are conflated | `Chunk` separates `embed_text` from `display_text` |
| Silent embedding failures | Embed-model profiles check against the *embedding model's* tokenizer (v0.2) |

## What supachunk is not

- **Not a chunking algorithm.** It adapts the splitters you already use — semchunk,
  Chonkie, LangChain text splitters.
- **Not a parser.** It accepts per-page or per-item text from Docling, PyMuPDF,
  MarkItDown and similar.
- **Not a vector store, embedder, retriever or LLM judge.** You pass in your own
  database client; supachunk colocates its document store with your vectors.
- **Not human-facing provenance.** Raw-text storage, raw-offset mapping, bounding boxes
  and highlighting are out of scope.

## The pipeline at a glance

```text
            ┌───────────── ingest ─────────────┐        ┌─────────── query ───────────┐

parser ──▶ build_canonical ──▶ splitter ──▶ align ──▶ vector DB ──▶ stitch ──▶ LLM context
 items      canonical text      chunk        chunks    (payloads     labelled
            segment table       strings      + spans    + vectors)   passages
            boundary index                   + IDs
                 │                                          ▲
                 └────────── document store ────────────────┘
                     (colocated with your vector DB)
```

Continue with [Installation](./installation.md) and the [Quickstart](./quickstart.md),
start with the [core concepts](./concepts/canonical-text.md), or read the
[design decisions](./design-decisions.md) behind the implementation.
