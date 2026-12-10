---
id: roadmap
title: Roadmap
sidebar_position: 90
---

# Roadmap

supachunk ships in milestones; the versioned scope comes from the
[product spec](https://github.com/jeff-vincent/supachunk/blob/main/spec.md).

## Done

| Milestone | Scope |
| --- | --- |
| **M1** | Canonical builder with default cleaner, segment table, boundary index |
| **M2** | `Chunk` type, deterministic IDs with golden vectors, payload helpers |
| **M3** *(partial)* | semchunk adapter with exact and fuzzy alignment |
| **M4** *(partial)* | Memory/SQLite/MongoDB stores; `stitch()` with bridging, snapping, ordering, budgets, labels |
| **M4.5** | Comparative benchmark suite (`benchmarks/`): naive-vs-supachunk flows on MongoDB Atlas Local with voyage-4-nano — found and fixed the fuzzy-confidence bug, produced the evidence-backed items below |

## Next (toward v0.1 and v0.2)

- **M5 — breadth**: Chonkie and LangChain adapters; pgvector, Qdrant and
  Chroma stores. Low risk: the alignment core, store contract tests and
  payload mappings already exist. **Release v0.1.**
- **M6 — differentiation evidence**: real-corpus benchmark against a
  small-to-big retriever baseline (ParentDocumentRetriever / LlamaIndex
  auto-merging) with natural questions; results gate how hard v0.2 leans on
  stitching claims.
- **M7 — benchmark-driven stitch hardening**: passage admission policy
  (score floor, per-document cap — from the distractor-healing finding),
  footnote links (promoted from P2 on the 40%-parity finding), explain mode.
- **M8 — agent ergonomics**: label handles (`[1]`), the `read_passage`
  resolver tool, citation validation.
- **M9**: embed-model profiles, chunk lint, embed/LLM text templating,
  span-based dedup. **Release v0.2.**

## Later (P2)

- Document cross-reference links (`[12]`, "see Table 4", `§3.2`) — typed
  links between spans, followed by `stitch()` within budget (footnote links
  moved up to M7).
- Provenance flags at ingest: injection patterns, secret/PII detection,
  cross-document boilerplate.
- Span-based retrieval evaluation, interoperating with SPANCHOR.
- Optional bounding-box passthrough (stored, never computed on).
- Embedding-model migration planning: which chunks need re-embedding after a
  model or parameter change.

## Design constraints that won't change

- Zero required dependencies; Python ≥ 3.10; typed; Linux/macOS/Windows.
- Deterministic, versioned IDs guarded by golden vectors.
- Features that use neither spans nor the chunk type stay out of the core.
