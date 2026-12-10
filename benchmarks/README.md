# Benchmarks: supachunk against serious baselines

Comparative benchmarks designed to let supachunk both shine and lose. The
same corpora and queries run through five flows; only the
preprocessing/assembly layer differs:

| Flow | What it is |
| --- | --- |
| `baseline` | raw page text, naive chunks, score-ordered join — what most pipelines ship |
| `cleaned-baseline` | supachunk's cleaner + naive chunks — **isolates cleaning from stitching** |
| `neighbor` | naive chunks expanded with ±1 stored neighbours at query time — parent-document / small-to-big stand-in |
| `sentence-window` | per-sentence embeddings swapped for ±2-sentence windows — LlamaIndex-style |
| `supachunk` | canonical text + spans + `stitch()` |

Shared across all flows: corpus, semchunk settings, voyage-4-nano embeddings,
MongoDB Atlas Local (Docker) with `$vectorSearch`, top-k and the token budget.

Two corpora:

- **Synthetic** (`corpus.py`): 10 docs × 5 designed query categories
  (`midsentence`, `bridge`, neutral `control`, adversarial `footnote`,
  `crosspage`), plus furniture, hyphenation artifacts, duplicated safety
  warnings and shared boilerplate. Multi-seed variance in `test_variance.py`.
- **Real** (`test_real_corpus.py`): pinned FastAPI documentation (MIT,
  tag 0.115.0 via `download_real_corpus.py`) with hand-written gold queries
  whose answers are verbatim substrings (`real_gold.jsonl`). No win is
  asserted for any flow here — numbers are recorded.

## Running

```bash
pip install -e . --group bench
python benchmarks/download_real_corpus.py   # once, for the real-corpus module
pytest benchmarks -s                        # not collected by the default run
```

Knobs: `SUPACHUNK_BENCH_MODEL`, `SUPACHUNK_BENCH_DOCS`, `SUPACHUNK_BENCH_K`,
`SUPACHUNK_BENCH_BUDGET`. Results print in the pytest terminal summary.

## Example results

One run (Apple Silicon, voyage-4-nano, k=5, 800-token budget):

```text
                               baseline  cleaned  neighbor  sent-window  supachunk
synthetic overall containment     46%      46%      46%        86%         86%
REAL corpus containment           33%       —       67%       100%         67%
REAL mean context tokens          121       —       310        719         241
wrong-doc value confusion         38%      38%      38%        48%         56%
furniture in crosspage contexts    17        0       63         93           0
variance (3 seeds, overall gap vs baseline): +36% / +39% / +40%
re-embed after top-of-doc edit: positional 100%  content-hash-naive 6%  supachunk 3%
admission-knob sweep (floor -> confusion/containment): 0.90 40%/86%  0.95 28%/84%  0.99 20%/46%
stitch p95 @1k docs: 0.08ms (memory), 0.33ms (SQLite); 300-page doc, 60 hits: ~13ms
```

## What the numbers do and don't say

**The honest adjudication.** Sentence-window retrieval ties supachunk on the
synthetic designed categories and *beats it on the real corpus* (100% vs
67%) — at 3× the context tokens (719 vs 241) and with the worst furniture
leakage (93 blobs inside cross-page answers). Against context-expanding
competitors, supachunk's claim is **not** raw containment: it is comparable
containment at a fraction of the tokens, with exact spans, source labels and
clean text. The ±1 `neighbor` flow loses the synthetic designed categories
only because the planted values sit two chunks away (45-word sentences at
18-word chunks) — on the real corpus it doubles the naive baseline.

**Cleaning vs stitching are separated.** The same-cleaner control proves the
furniture/hyphenation wins belong to the cleaner (cleaned-baseline also
scores 0 leaks), and the designed-category wins belong to stitching
(cleaned-baseline still scores 0% there).

**ID stability is content addressing, not magic.** A naive pipeline that
hashes chunk text gets 6% re-embedding, essentially matching supachunk's
3–7%; positional identity gets 97–100%. supachunk's contribution is doing
content addressing by default, correctly normalized and (since schema v2)
occurrence-disambiguated.

**Variance.** The synthetic headline gap holds at +36–40% across three
independently generated corpora; with 50 queries per seed each query is 2
points, so treat single-run digits accordingly.

## Findings log

1. **Fixed:** fuzzy-confidence rejected token-identical chunks under heavy
   whitespace mangling (raw `SequenceMatcher` ratio) → fixed 0.99 confidence;
   mangling success 78% → 100%.
2. **Fixed:** repeated boilerplate produced colliding chunk IDs (2.4% of
   chunks), so ID-keyed upserts silently dropped locations → ID schema v2
   adds an occurrence ordinal; collisions now 0.
3. **Fixed (knob):** healing completes distractors' sentences too (confusion
   56% vs 38%; sentence-window shows 48% — it's a family trait of
   context-expanding retrieval). `Policy.relative_score_floor` +
   `max_passages_per_doc` buy it back: floor 0.95 reaches 28% confusion at
   84% containment. Default remains off; the sweep shows the trade.
4. **Open (P2 evidence):** footnote-held values stay at 30% parity for every
   flow — only typed footnote links can fix this.
5. **Open:** content-normalizing splitters (dropped commas, bullet prefixes,
   rejoined hyphenation, ellipsis truncation) fail loudly rather than align;
   widening the fuzzy fallback is a candidate improvement.
6. **Open:** labels + whole-passage dropping underfill tight budgets (68% at
   120 tokens, using 87 of them).
7. **Not yet measured:** containment shows evidence reached the context, not
   that a model answers correctly from it; an LLM-judged end-to-end accuracy
   metric is future work.
