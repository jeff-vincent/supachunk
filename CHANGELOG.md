# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed

- `stitch()` budget enforcement now includes discontinuity markers: markers
  were assigned after the budget loop, so their rendered cost (`[...]` plus
  a newline) could overrun the budget — invisible under the slack-bearing
  default counter, a hard 801/800 overflow under an exact tiktoken counter
  (caught by the H2H T5 acceptance run). The budget is re-enforced on the
  final marked rendering, dropping whole passages from the low-score end.

### Changed

- **Conservative dehyphenation is the new default** (H2H addendum A1).
  `CleaningProfile.dehyphenate: Literal["off", "conservative", "aggressive"]`
  replaces the `dehyphenate_line_breaks` boolean (deprecated: `True` maps to
  `"aggressive"`, `False` to `"off"`). An audit of 84 FinanceBench PDFs found
  ~75% of end-of-line hyphens are genuine (forward-looking, year-on-year), so
  the old unconditional join corrupted text. Conservative mode joins only when
  the joined word is attested in the document vocabulary (built by
  `build_canonical`) or `CleaningProfile.dehyphenation_wordlist`, and the
  hyphenated form is not attested inline elsewhere; ambiguous, unknown and
  numeric cases keep the hyphen and drop only the line break. Hyphens at item
  boundaries are never joined. New report counters: `dehyphenation.joined`,
  `dehyphenation.kept`, `dehyphenation.item_boundary_kept` (previously a
  single `dehyphenation` count). New public API: `HyphenationVocabulary`,
  `build_hyphenation_vocabulary`, and the `vocabulary` keyword on
  `default_cleaner`. Canonical hashes of documents containing line-break
  hyphens change under the new default.

### Added

- `Policy.relative_score_floor` and `Policy.max_passages_per_doc` — passage
  admission knobs for trading recall against attribution precision
  (benchmark-driven: healing surfaces wrong-document values; a 0.95 floor cut
  confusion from 56% to 28% at ~2 points of containment).
- `Policy.expand_to_budget` — spend unused budget growing passages outward
  paragraph-by-paragraph (best score first, footnote/furniture-blocked,
  sibling-overlap-safe), addressing whole-passage dropping's underfill.
- M6 benchmark rigor: same-cleaner control, ±1-neighbor and sentence-window
  baselines, a sentence-granularity supachunk flow (separating retrieval
  granularity from assembly), multi-seed variance, content-mangler alignment
  stress, edit-position-controlled stability with a content-hash-identity
  control, a real-corpus harness (pinned FastAPI docs, 55 verbatim gold
  queries, retrieval-vs-assembly miss attribution) and a Docling PDF-corpus
  harness.
- M6.2 PDF gate (run; verdict pending power): Docling-parsed adversarial
  PDF corpus (two-column ACL papers CC-BY, NIST SP 800-63-3 public domain)
  with page-anchored gold and cross-page straddles; pypdf raw text as the
  true naive input; conversions disk-cached. The initial significant
  pipeline win (p=0.031) was traced to ligature/hyphenation metric
  artifacts by an evidence audit; containment now folds encodings on both
  sides (benchmarks/scoring.py), after which the PDF comparison is
  suggestive (p=0.062, n=18) with neighbor tying supachunk, while the
  prose supachunk-vs-naive result became significant (+8/-1, p=0.039).
  The genuine raw-extraction failures are the two cross-page straddles
  broken by interleaved furniture. 330 Docling-typed furniture items, 100%
  removed; page-label accuracy 9/10; PDF miss attribution recorded.
- M6.1 statistical rigor: exact paired McNemar on per-query outcomes for
  every claimed comparison; fair-assembly baselines (interval-merged
  neighbor expansion, sentence-deduped windows); whitespace-normalized
  containment; straddle-aware retrieval-miss attribution; budget-attached
  results (800/240 tokens); env-gated Starlette holdout set (n=26, run
  once) validating the dev-chosen admission floor. Headline demotion:
  supachunk vs naive on the real corpus is comparable (p=0.07), and the
  flows converge at 84% — the measured differentiators are ~1/3 the tokens
  of window-based retrieval (a modest ~20% vs neighbor expansion), graceful
  degradation under tight budgets where windows collapse, and zero
  supachunk/+expand assembly misses at the 800-token budget.

### Changed

- The default stitch token counter reserves two tokens per passage for
  inter-passage separators — saturated contexts previously exceeded the
  budget by a few tokens once passages were joined into one string.
- Chunk ID schema v2: IDs now include an occurrence ordinal among
  identical-text chunks within a document, so repeated boilerplate no longer
  collides (ID-keyed upserts previously dropped locations silently). Schema
  v1 remains available via `chunk_id(..., schema_version=1)`; golden vectors
  exist for both versions.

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
