---
id: design-decisions
title: Design decisions
sidebar_position: 80
---

# Design decisions

The spec leaves several behaviours open; this page records what the
implementation chose and why. Everything here is enforced by tests.

## Spans

- **Empty spans overlap nothing.** `[5, 5)` is the empty set, so
  `overlaps()` is false against everything — this keeps `segments_in()` and
  stitch-time dedup consistent.
- **`touches()` includes exact adjacency** (`[0, 10)` touches `[10, 20)`), and
  `union()` requires `touches()` — merging disjoint spans is always an explicit
  bridging decision, never an accident.
- Spans validate `0 <= start <= end` at construction; invalid spans fail fast
  rather than corrupting arithmetic downstream.

## Cleaning: rule order makes idempotence provable

The default cleaner applies rules in a fixed order chosen so that no rule can
re-create input for an earlier rule:

1. control & zero-width removal
2. `(cid:NNN)` removal, **to fixpoint** (removing one artifact can expose
   another: `(c(cid:1)id:2)`)
3. de-hyphenation of line-broken words
4. whitespace collapsing
5. Unicode NFC **last** — removals can rejoin combining sequences
   (`e + ZWSP + ́` → `e + ́`), so normalizing earlier would break idempotence

Idempotence (`clean(clean(x)) == clean(x)`) is property-tested with Hypothesis
over arbitrary input.

### Opt-in profile heuristics

| Rule | Trigger | Never fires on |
| --- | --- | --- |
| `repeated_headers_footers` | identical normalized text on ≥ 3 distinct pages, ≤ 80 chars | headings |
| `toc` | ≥ 3 dot-leader lines (`.... 23`) in one item | headings |
| `boilerplate` | copyright/"all rights reserved" patterns, ≤ 200 chars | headings |

Repeated-header detection needs cross-item frequency, so it runs as a
pre-pass in `build_canonical`, not per item. A **custom cleaner replaces the
built-in entirely** — profiles only configure the built-in one.

## Canonical text and segments

- **Separators belong to no segment.** The text between segments is a gap;
  `segment_at()` resolves offsets inside a separator to the nearest *preceding*
  segment, which is the right answer for section attribution.
- **Canonical text is the only text authority.** Aligned chunks always carry
  the canonical slice as `display_text` — even after fuzzy alignment, the
  splitter's (whitespace-mangled) string is discarded in favour of
  `doc.text[span]`.

## Boundary index

- **Paragraph = segment.** Each parser item is one block, so paragraph
  boundaries come free from the segment table.
- Sentence detection is one conservative regex (terminal punctuation,
  optional closing quotes/brackets, whitespace, then an
  uppercase/digit/opening-quote start). No language models, no tokenizers —
  determinism beats recall here, because snapping only ever *expands*.
- Starts and ends are stored as **parallel sorted arrays**, so snapping is two
  bisects at query time.
- Stores do **not** serialize the boundary index: it is deterministic, so
  SQLite and MongoDB rebuild it on load from text + segments. This keeps
  stored records smaller and immune to index-format drift.
- Section depth comes from `len(section_path)` of the heading item; a section
  ends where the next heading of equal or shallower depth begins.

## Chunk IDs

Schema version 2:

```text
sha256("supachunk-id" \0 "2" \0 canonical_hash \0 occurrence \0 normalize(chunk_text))
```

where `normalize` collapses whitespace runs to single spaces and strips the
ends, and `occurrence` counts prior chunks with identical normalized text in
the same document. The ordinal came out of benchmarking: repeated boilerplate
collided (2.4% of chunks), so ID-keyed upserts silently dropped locations;
counting only identical chunks keeps the ordinal stable under edits anywhere
else. Full hex digest — no truncation, no collision budget to reason about.
Unknown schema versions raise instead of guessing. Each version is pinned by
golden vectors; see [Chunk IDs](./guides/chunk-ids.md).

## Alignment

Three stages, strongest first:

1. **Exact** `str.find` from the cursor.
2. **Stripped exact** — splitters that only add leading/trailing whitespace
   still get confidence 1.0.
3. **Fuzzy**: the chunk's non-whitespace tokens joined by `\s+` as a regex.
   Tokens match verbatim by construction, so a fuzzy match differs from the
   canonical slice only in whitespace; it carries a fixed confidence of
   **0.99** — below 1.0 to signal non-verbatim alignment, floor-checked
   against `min_confidence` (default 0.9). (An earlier draft scored a raw
   `SequenceMatcher` ratio here; the benchmark suite showed tab-mangling
   splitters failing token-identical alignments, which is why the semantics
   changed.)

The left-to-right cursor advances to `previous_start + 1`, not `previous_end` —
so repeated text resolves in order *and* overlapping chunkers work.

## Payloads

Flat keys (`span_start`/`span_end`, lists for sequences), a
`payload_schema_version` field, and a forgiving reader: `from_payload` ignores
unknown keys (`_id`, `score`, `embedding`), so raw MongoDB/Qdrant hits can be
passed straight in. Missing or mistyped required fields raise `PayloadError`.

## Document stores

- **MongoDB uses two collections**: `supachunk_documents` (one immutable
  record per `canonical_hash`, `$setOnInsert`-only) and
  `supachunk_documents_ids` (the `doc_id → canonical_hash` mapping). This
  keeps records immutable while letting re-ingest repoint a `doc_id` and
  letting several `doc_id`s share one identical document. SQLite mirrors the
  same two-table shape.
- All stores pass one shared contract test suite: round-trip, lookup by hash,
  immutability under re-put, re-ingest repointing, missing-key errors.

## Stitching

- **Bridging** is capped per passage (`max_bridged_per_passage`) and the
  counter resets when a passage is flushed. A gap is never bridged if any
  footnote or furniture segment overlaps the gap region.
- **Snap, then re-merge**: snapping can make adjacent passages overlap, so
  spans are unioned a second time after snapping.
- **Budget** drops the *lowest-scored whole passage* repeatedly until the
  rendered total (labels included) fits. No truncation — a cut-off passage
  would reintroduce the fragment problem stitching exists to fix.
- The default token counter is `ceil(len/4)` — a documented heuristic, not a
  tokenizer. Pass `Policy(token_counter=...)` for exact counts.
- **Page ranges use printed labels only when every touched page has one**;
  otherwise PDF indexes. Mixing the two silently would corrupt attribution.
- The label's `{section}` is the last element of the *deepest common* section
  path of the passage's segments.
- The discontinuity marker is attached to the *following* passage
  (`Passage.leading_marker`) so each passage still renders independently.
- Ordering: documents by their best passage score (ties broken by `doc_id`
  for determinism), passages within a document by position.

## Failure policy

Ambiguity never degrades silently: unalignable chunks raise `AlignmentError`,
stale indexes raise `CanonicalHashMismatchError`, malformed payloads raise
`PayloadError`, missing documents raise `DocumentNotFoundError`.
