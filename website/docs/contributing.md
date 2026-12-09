---
id: contributing
title: Contributing
sidebar_position: 91
---

# Contributing

## Setup

```bash
git clone https://github.com/jeff-vincent/span-aware-chunk-enhancer
cd span-aware-chunk-enhancer
python -m venv .venv && source .venv/bin/activate
pip install -e . --group dev
```

## Checks

CI runs all of these on Linux, macOS and Windows across Python 3.10–3.13:

```bash
pytest                      # unit + integration tests
ruff check .                # lint
ruff format --check .       # formatting (also formats Python in markdown)
mypy                        # strict type checking
```

## Testing conventions

- **Property tests** (Hypothesis) for the canonical builder: every segment range must
  resolve to its item text, over random items and separators.
- **Idempotence tests** for every cleaner rule, plus the body-text-is-never-removed
  guarantee.
- **Round-trip tests** per splitter adapter, including splitters that alter whitespace.
- **Golden vectors** for chunk IDs: never edit a released version's vectors — bump
  `ID_SCHEMA_VERSION` instead.
- **Stitching cases**: overlapping, adjacent, gap-bridged, footnote-blocked and
  cross-document, plus budget and ordering behaviour.

Milestone-scoped test stubs already exist and are skip-marked (e.g.
`M1 scaffold: ...`); implementing a milestone means un-skipping and filling in its
tests.

## Ground rules

- **Zero required dependencies** in the core. Database clients are passed in, never
  created; splitters import lazily behind extras.
- **Determinism is a feature.** Cleaning, boundary detection, IDs and stitching must be
  reproducible — no randomness, no environment-dependent behaviour.
- **Fail loudly.** Ambiguous alignment, hash mismatches and malformed payloads raise;
  they never guess.
- Features that use neither spans nor the chunk type belong outside the core.

## Docs

This site lives in [`website/`](https://github.com/jeff-vincent/span-aware-chunk-enhancer/tree/main/website):

```bash
cd website
npm install
npm start        # live-reload dev server
npm run build    # what CI deploys to GitHub Pages
```
