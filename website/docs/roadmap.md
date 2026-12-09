---
id: roadmap
title: Roadmap
sidebar_position: 90
---

# Roadmap

supachunk ships in milestones; the versioned scope comes from the
[product spec](https://github.com/jeff-vincent/span-aware-chunk-enhancer/blob/main/spec.md).

## v0.1 (P0) — the span spine

| Milestone | Scope |
| --- | --- |
| **M1** | Canonical builder with default cleaner, segment table, boundary index |
| **M2** | `Chunk` type, deterministic IDs, payload helpers |
| **M3** | Adapters for semchunk, Chonkie and LangChain |
| **M4** | Document stores and `stitch()` with labels — **release v0.1** |

## v0.2 (P1)

- **Label handles** — short stable handles (`[1]`) mapped to chunk IDs, persistable per
  conversation.
- **Passage resolver tool** — `read_passage(label, expand)` as a plain function with a
  JSON schema, so a model can re-read a cited passage with wider context under a hard
  token cap.
- **Citation validation** — check that labels in a model answer exist in the context
  that was sent.
- **Explain mode for `stitch()`** — per passage: why each chunk was included, bridged
  or expanded.
- **Embed-model profiles** — query/passage prefixes, the embedding model's real
  tokenizer max length, truncation flags (tokenizers behind optional extras).
- **Chunk lint** — mid-sentence starts, tiny chunks, split tables, unclosed code
  fences, plus standalone-ness scoring (dangling references, leading pronouns).
- **Embed/LLM text templating** — section breadcrumb and title in `embed_text` without
  changing `display_text`.
- **Span-based dedup** — exact overlap removal at context-assembly time.

## Later (P2)

- Document cross-reference links (`[12]`, "see Table 4", `§3.2`, footnote markers) —
  typed links between spans, followed by `stitch()` within budget.
- Provenance flags at ingest: injection patterns, secret/PII detection, cross-document
  boilerplate.
- Span-based retrieval evaluation, interoperating with SPANCHOR.
- Optional bounding-box passthrough (stored, never computed on).
- Embedding-model migration planning: which chunks need re-embedding after a model or
  parameter change.

## Design constraints that won't change

- Zero required dependencies; Python ≥ 3.10; typed; Linux/macOS/Windows.
- Deterministic, versioned IDs guarded by golden vectors.
- Features that use neither spans nor the chunk type stay out of the core.
