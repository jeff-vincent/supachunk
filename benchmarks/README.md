# Benchmarks: supachunk vs. a naive pipeline

Parallel-flow benchmarks that validate supachunk's usefulness — and hunt for
its weaknesses — before more stores and adapters get built (spec section 11:
*"benchmark before building P1"*). The same synthetic corpus and the same
queries run through two pipelines; only the layer supachunk provides differs:

| | Baseline (no supachunk) | supachunk |
| --- | --- | --- |
| Ingest | raw page text joined, semchunk, `{text, doc_id, seq}` payloads | `build_canonical` → `align` → span payloads + `MongoDocStore` |
| Store | MongoDB Atlas Local (Docker), `$vectorSearch` | same database, same index settings |
| Embeddings | voyage-4-nano via sentence-transformers | same model, same chunk size |
| Query | top-k hits, texts joined score-first under a token budget | top-k hits, `stitch()` under the same budget |

## Query categories

Five per document — designed wins, neutral controls, and designed losses:

| Category | Design | Expectation |
| --- | --- | --- |
| `midsentence` | value past a mid-sentence chunk cut | supachunk wins via sentence snapping |
| `bridge` | value stranded between two retrieved neighbours | supachunk wins via gap bridging |
| `control` | compact fact inside one chunk | parity; any supachunk loss is a bug |
| `footnote` | value in a footnote stitching refuses to bridge into | adversarial; parity or loss, motivates P2 footnote linking |
| `crosspage` | sentence split across a page break | parity on containment; baseline interleaves furniture with the answer |

Plus: duplicated safety-warning paragraphs (ID-collision probe), shared legal
boilerplate (retrieval noise), page furniture and a hyphenation artifact.

## Modules

- `test_quality.py` — containment per category, wrong-document value
  confusion, furniture/artifact leakage, crosspage cleanliness (Docker + model)
- `test_budget.py` — budget sweep (cost of labels under pressure) and gap
  sweep (containment vs bridged-noise ratio) (Docker + model)
- `test_chunk_sizes.py` — containment at 10/36-word chunks (Docker + model)
- `test_latency.py` — assembly overhead and end-to-end query latency (Docker + model)
- `test_scale.py` — stitch p50/p95 on a 1,000-doc corpus (memory and SQLite
  stores) and a 300-page pathological document (no Docker, no model)
- `test_alignment_stress.py` — whitespace-mangling splitters, content
  corruption, confidence thresholds, duplicate-ID rate, throughput (no Docker,
  no model)
- `test_stability.py` — re-embedding cost after a document edit (no Docker,
  no model)

## Running

Requires Docker (for `mongodb/mongodb-atlas-local`) and ~1 GB for the
embedding model on first run.

```bash
pip install -e . --group bench
pytest benchmarks -s          # not collected by the default test run
```

Knobs: `SUPACHUNK_BENCH_MODEL` (default `MongoDB/voyage-4-nano`),
`SUPACHUNK_BENCH_DOCS` (default `10`), `SUPACHUNK_BENCH_K` (default `5`),
`SUPACHUNK_BENCH_BUDGET` (default `800` tokens). A comparison table prints in
the pytest terminal summary.

## Example results

One run (Apple Silicon, Docker 29, `MongoDB/voyage-4-nano`, 10 docs /
50 queries, k=5, 800-token budget — numbers vary by machine):

```text
containment/midsentence                baseline 0%      supachunk 100%
containment/bridge                     baseline 0%      supachunk 100%
containment/control                    baseline 100%    supachunk 100%
containment/footnote                   baseline 40%     supachunk 40%   <- improvement opportunity
containment/crosspage                  baseline 100%    supachunk 100%
containment/overall                    baseline 48%     supachunk 88%
wrong-doc value confusion              baseline 38%     supachunk 56%   <- improvement opportunity
budget sweep @120 tokens               baseline 48%     supachunk 66%
budget sweep @240..960 tokens          baseline 48%     supachunk 88%
gap sweep @gap=0 / 150 / 400 / 1200    68% / 88% / 88% / 88% contained; noise 25% / 28% / 42% / 48%
chunk-size sweep @10 / @36 words       baseline 0% / 50%   supachunk 100% / 100%
furniture in stored chunks             baseline 50      supachunk 0
furniture inside crosspage contexts    baseline 19      supachunk 0
intact 'performance' stored            baseline 0       supachunk 10
re-embed needed after one edit         baseline 97%     supachunk 7%
assembly latency (mean)                baseline 0.00ms  supachunk 2.6ms
stitch @1k docs (memory / sqlite)      p95 0.09ms / 0.30ms
stitch on 300-page doc (60 hits)       ~13ms -> 54 passages
fuzzy alignment under mangling         success 100%, min confidence 0.99
duplicate chunk-ids (boilerplate)      2.4% of chunks
```

The corpus is *designed* to exercise these failure modes, so containment gaps
are upper bounds, not general-corpus claims — but the mechanism demonstrated
(identical hits, radically different context) is the span-based assembly
argument, delivered at ~3ms of overhead.

## Findings so far

1. **Fixed during benchmarking** — fuzzy-alignment confidence originally used
   a raw `SequenceMatcher` ratio, so tab- or padding-heavy splitters failed
   alignment on token-identical chunks. The fallback only ever tolerates
   whitespace, so token-identical matches now carry a fixed 0.99 confidence;
   mangling success went 78% → 100%.
2. **Footnote blind spot (by design, P2)** — stitching never bridges into
   footnotes, so footnote-held values are only found by direct retrieval:
   parity with the baseline at 40%. Typed cross-reference links (spec P2)
   are the fix.
3. **Healing helps distractors too** — snapping/bridging completes sentences
   for wrong-document hits, surfacing their values: confusion 56% vs the
   baseline's 38%, whose cut fragments accidentally hide competing values.
   Candidate improvements: a score floor or per-document passage cap in
   `Policy`. Labels mitigate by attributing every passage.
4. **Labels cost budget** — at a 120-token budget supachunk drops to 66%
   (from 88%): labels plus whole-passage dropping underfill tight budgets
   (86 of 120 tokens used). Compact label templates matter.
5. **Gap tuning guidance** — containment plateaus by `gap=150` on this
   corpus while bridged-noise keeps climbing (25% → 48% at `gap=1200`);
   conservative defaults are right, and explain-mode (v0.2) will make this
   visible per passage.
6. **Content-addressed IDs deduplicate boilerplate** — 2.4% of chunks share
   IDs due to repeated safety warnings; identical text, identical ID is
   intended, but payload upserts keyed by chunk_id will silently collapse
   them — worth documenting for users.
