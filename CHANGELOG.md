# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Project scaffold: package layout, typed API stubs, test structure, CI and
  PyPI release workflows.
- Docusaurus documentation site under `website/`, deployed to GitHub Pages.
- Full v0.1 core implementation: canonical builder with default cleaner and
  opt-in profiles, segment table, boundary index, `Span`, `Chunk` payloads,
  deterministic IDs with golden vectors, exact/fuzzy alignment, semchunk
  adapter, in-memory/SQLite/MongoDB document stores, and `stitch()` with gap
  bridging, boundary snapping, ordering, token budgets and labels.
