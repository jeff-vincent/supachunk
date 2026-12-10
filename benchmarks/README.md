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
| `supachunk-sent` | supachunk with sentence-granularity chunks — separates retrieval granularity from assembly |
| `supachunk+expand` | supachunk with `Policy(expand_to_budget=True)` — unused budget spent on paragraph expansion |

Shared across all flows: corpus, semchunk settings, voyage-4-nano embeddings,
MongoDB Atlas Local (Docker) with `$vectorSearch`, top-k and the token budget.

Two corpora:

- **Synthetic** (`corpus.py`): 10 docs × 5 designed query categories
  (`midsentence`, `bridge`, neutral `control`, adversarial `footnote`,
  `crosspage`), plus furniture, hyphenation artifacts, duplicated safety
  warnings and shared boilerplate. Multi-seed variance in `test_variance.py`.
- **Real** (`test_real_corpus.py`): pinned FastAPI documentation (MIT,
  tag 0.115.0 via `download_real_corpus.py`, 12 files) with **55**
  hand-written gold queries whose answers are verbatim substrings
  (`real_gold.jsonl`). Misses are attributed to retrieval vs assembly. No
  win is asserted for any flow here — numbers are recorded.
- **PDF** (`test_pdf_corpus.py`): Docling-parsed PDFs with typed furniture
  and real page numbers — the harness for supachunk's page/furniture
  claims. Skips unless `docling` is installed and a corpus + gold set are
  prepared (see `pdf_corpus.py`).

## Running

```bash
pip install -e . --group bench
python benchmarks/download_real_corpus.py   # once, for the real-corpus module
pytest benchmarks -s                        # not collected by the default run
```

Knobs: `SUPACHUNK_BENCH_MODEL`, `SUPACHUNK_BENCH_DOCS`, `SUPACHUNK_BENCH_K`,
`SUPACHUNK_BENCH_BUDGET`. Results print in the pytest terminal summary.

## Example results

One run (Apple Silicon, voyage-4-nano, k=5, 800-token budget). Synthetic:
10 docs, 50 queries/seed; real corpus: pinned FastAPI docs, **n=55** gold
queries:

```text
                           baseline  cleaned  neighbor  sent-window  supachunk  supa-sent  supa+expand
synthetic overall             46%      46%      46%        86%         86%        86%         86%
REAL containment (n=55)       71%       —       80%        80%         84%        84%         87%
REAL mean context tokens      122       —       333        687         229        208         758
REAL misses (retr/assembly)  16/0       —      11/0        7/4         9/0        8/1         7/0
wrong-doc value confusion     38%      38%      38%        48%         56%        42%         70%
furniture in crosspage ctx     17        0       63         93           0          0           0
variance (3 seeds): gap vs baseline +36% / +39% / +40%
re-embed after top edit: positional 100%  content-hash-naive 6%  supachunk 3%
admission sweep (floor -> confusion/containment): 0.90 40%/86%  0.95 28%/84%  0.99 20%/46%
stitch p95 @1k docs: 0.09ms (memory), 0.32ms (SQLite); 300-page doc, 60 hits: ~13ms
```

## What the numbers do and don't say

**Real corpus, adequately sampled.** At n=6 (an earlier revision)
sentence-window appeared to win 100% vs 67% — one or two questions of
difference. At n=55 the ordering is supachunk+expand 87% > supachunk /
supachunk-sent 84% > sentence-window / neighbor 80% > naive 71%, with
supachunk using a third of sentence-window's tokens. Treat ±2 points as
noise even at this n.

**Miss attribution separates layers.** supachunk's 9 real-corpus misses are
*all retrieval misses* (no retrieved unit contained the evidence) — zero
assembly misses. Sentence-window's gap is partly assembly (4 of 11 misses
lost retrieved evidence to budget-dropped windows). Fixing supachunk's
remaining misses is an embedding problem, not a stitching problem.

**Budget utilization was a real lever.** `Policy(expand_to_budget=True)`
converts unused budget (229 of 800 tokens) into containment (+3 points, the
best flow) — at the price of more surfaced distractor values (confusion
70%) and ~36ms assembly. Granularity is the cheaper confusion fix:
sentence-level supachunk chunks cut confusion to 42% at identical
containment.

**Cleaning vs stitching are separated.** The same-cleaner control proves the
furniture/hyphenation wins belong to the cleaner and the designed-category
wins to stitching. The ±1 `neighbor` flow loses the synthetic designed
categories only because planted values sit two chunks away; it performs
honestly on the real corpus.

**ID stability is content addressing, not magic.** A naive pipeline hashing
chunk text gets 6% re-embedding vs supachunk's 3–7%; positional identity
gets 97–100%. supachunk's contribution is doing it by default, normalized
and occurrence-disambiguated.

**Positioning.** The defensible claim: *containment at or above
context-expanding retrievers at a fraction of the tokens, with exact spans,
source labels, clean text and zero assembly losses* — not "better
retrieval".

## Findings log

1. **Fixed:** fuzzy-confidence rejected token-identical chunks under heavy
   whitespace mangling (raw `SequenceMatcher` ratio) → fixed 0.99 confidence;
   mangling success 78% → 100%.
2. **Fixed:** repeated boilerplate produced colliding chunk IDs (2.4% of
   chunks), so ID-keyed upserts silently dropped locations → ID schema v2
   adds an occurrence ordinal; collisions now 0. (Caveat, documented:
   adding/removing an earlier duplicate of the same text shifts later
   duplicates' ordinals within that group.)
3. **Fixed (knob):** healing completes distractors' sentences too (a family
   trait: sentence-window 48%, supachunk 56%, expand 70%).
   `Policy.relative_score_floor` + `max_passages_per_doc` buy it back
   (floor 0.95 → 28% at 84% containment), and sentence-granularity chunks
   cut it to 42% with no containment loss.
4. **Fixed:** per-passage budget costs ignored inter-passage join
   separators, so saturated contexts could exceed the budget by a few
   tokens (805/800, caught by the n=55 run) → the default counter now
   reserves 2 tokens per passage, with the bound proven for any passage
   count.
5. **Fixed (lever):** whole-passage dropping underfilled budgets;
   `Policy(expand_to_budget=True)` grows passages paragraph-wise into
   unused budget and is the best real-corpus flow (+3 points).
6. **Open (P2 evidence):** footnote-held values stay at ~30% parity for
   every flow — only typed footnote links can fix this. (This read 40% in
   an earlier corpus revision; the corpus generator changed products and
   values between revisions, and at 10 queries per category each query is
   10 points.)
7. **Open:** content-normalizing splitters (dropped commas, bullet prefixes,
   rejoined hyphenation, ellipsis truncation) fail loudly rather than align;
   widening the fuzzy fallback is a candidate improvement.
8. **Open:** PDF corpus via Docling — the harness ships
   (`pdf_corpus.py`, `test_pdf_corpus.py`, skipped without `docling` and a
   prepared corpus); page labels, furniture cleaning and cross-page
   handling on real parser output are the next evidence to collect.
9. **Not yet measured:** containment proves the evidence reached the
   context, not that a model answers correctly from it; an LLM-judged
   end-to-end accuracy metric is future work.
