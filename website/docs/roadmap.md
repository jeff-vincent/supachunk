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
| **M3** | semchunk, Chonkie and LangChain adapters (exact + fuzzy alignment; Chonkie native offsets trusted only after verification) |
| **M4** | All six stores — memory, SQLite, MongoDB, pgvector, Qdrant, Chroma — behind one contract test suite; `stitch()` with bridging, snapping, ordering, budgets, labels |
| **M4.5** | Comparative benchmark suite (`benchmarks/`): naive-vs-supachunk flows on MongoDB Atlas Local with voyage-4-nano — found and fixed the fuzzy-confidence bug, produced the evidence-backed items below |
| **M5** | Adapter/store breadth completing M3 and M4 — **released as v0.1.0** |
| **M6** | Benchmark rigor: same-cleaner control, ±1-neighbor and sentence-window stand-in baselines, sentence-granularity supachunk flow, multi-seed variance, content-hash stability control, 55-query real-corpus harness with retrieval-vs-assembly miss attribution, Docling PDF harness. Landed: ID schema v2, admission knobs, `expand_to_budget`, separator-aware budget counting. |
| **M6.1** | Statistical rigor: paired exact McNemar, fair-assembly baselines, whitespace-normalized containment, straddle-aware miss rule, budget-attached results, Starlette holdout (no-regression check). Verdict: the flows converge at 84% @800 (supachunk vs naive p=0.07, comparable); differentiators are ~⅓ the tokens of window-based retrieval (modest ~20% vs neighbor expansion), graceful tight-budget degradation, zero supachunk/+expand assembly misses, spans/labels/cleanliness. |

## Next (toward v0.2)

- **M7 — benchmark-driven stitch hardening**: footnote links (every flow
  stuck at 30% parity on footnote-held values), explain mode, and widening
  fuzzy alignment toward content-normalizing splitters (currently loud
  failure by design). The passage admission knobs (`relative_score_floor`,
  `max_passages_per_doc`) already landed with M6.
- **M7.5 — LLM-judged evaluation**: larger real corpus with end-to-end
  answer accuracy; containment proves the evidence arrived, not that models
  answer correctly from it.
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
