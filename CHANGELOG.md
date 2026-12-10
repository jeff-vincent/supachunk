# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-09

### Added

- Project scaffold: package layout, typed API stubs, test structure, CI and
  PyPI release workflows.
- Docusaurus documentation site under `website/`, deployed to GitHub Pages.
- Full v0.1 core implementation: canonical builder with default cleaner and
  opt-in profiles, segment table, boundary index, `Span`, `Chunk` payloads,
  deterministic IDs with golden vectors, exact/fuzzy alignment, semchunk
  adapter, in-memory/SQLite/MongoDB document stores, and `stitch()` with gap
  bridging, boundary snapping, ordering, token budgets and labels.
- Comparative benchmark suite under `benchmarks/`: parallel naive-vs-supachunk
  flows against Dockerized MongoDB Atlas Local with voyage-4-nano embeddings,
  covering containment, cleanliness, confusion, budget/gap/chunk-size sweeps,
  scale latency, alignment stress and ID stability.
- M5 breadth: Chonkie adapter (trust-and-verify native offsets) and LangChain
  text splitter adapter; pgvector, Qdrant and Chroma document stores, all
  wrapping caller-supplied clients; one shared store contract test suite
  across all six backends, with a CI job running against a real pgvector
  Postgres service, Qdrant local mode and Chroma ephemeral mode.

### Fixed

- Fuzzy alignment no longer rejects token-identical chunks with heavy
  whitespace mangling (tabs, padding); whitespace-only fuzzy matches now
  carry a fixed 0.99 confidence instead of a raw similarity ratio.
