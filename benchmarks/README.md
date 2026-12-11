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

One run (Apple Silicon, voyage-4-nano, k=5). Synthetic: 10 docs, 50
queries/seed. Dev real corpus: pinned FastAPI docs, **n=55**. Holdout (run
once, never tuned against): pinned Starlette docs, **n=26**:

```text
                           baseline  cleaned  neighbor  sent-window  supachunk  supa-sent  supa+expand
synthetic overall             46%      46%      52%        86%         86%        86%         86%
REAL @800 (n=55)              73%       —       84%        84%         84%        84%         87%
REAL @240 (n=55)              73%       —       76%        24%         76%        80%         78%
REAL mean tokens @800         122       —       285        635         229        208         758
REAL misses @800 (retr/asm)  15/0       —       9/0        6/3         9/0        8/1         7/0
HOLDOUT @800 (n=26)           85%       —       92%        92%         92%         —          96%

paired McNemar @800 (real, n=55):
  supachunk vs baseline        +7/-1  p=0.070  comparable (not significant)
  supachunk vs neighbor        +1/-1  p=1.000  comparable
  supachunk vs sentence-window +5/-5  p=1.000  comparable
  supachunk+expand vs supachunk +2/-0 p=0.500  comparable
  synthetic supachunk vs cleaned-baseline +20/-0  p<0.0001  significant
HOLDOUT floor=0.95 validation: 88% vs 92% unfloored (within tolerance)
wrong-doc value confusion (synthetic): naive 38%  sent-window 48%  supachunk 56%  supa-sent 42%  expand 70%
re-embed after top edit: positional 100%  content-hash-naive 6%  supachunk 3%
stitch p95 @1k docs: 0.09ms (memory), 0.32ms (SQLite)
```

## Measurement rules (M6.1)

- **Containment** is whitespace-normalized on both sides: evidence wraps
  across source lines in raw text, and penalizing a flow for `\n` vs space
  would be a metric artifact.
- **Fair assembly**: the neighbor baseline interval-merges overlapping
  expansions; the sentence-window baseline dedupes at sentence level
  (greedy by score) — both are competent implementations, not strawmen.
- **Retrieval-miss rule (straddle-aware)**: evidence counts as retrieved if
  it appears in one retrieved unit or in the merged text of adjacent
  retrieved units (consecutive seqs / touching spans). Misses with
  retrieved evidence are assembly misses.
- **Paired statistics**: exact McNemar on per-query outcomes; deltas that do
  not survive are reported as *comparable*, never as wins.
- **Budgets attached**: every containment number carries its token budget.
- **Holdout discipline**: the Starlette set is env-gated
  (`SUPACHUNK_HOLDOUT=1`), run once per claim revision, tuned against never.

## What the numbers do and don't say

**After fairness fixes, the real-corpus flows converge.** Competent
neighbor expansion and sentence-window dedupe tie supachunk at 84% @800;
supachunk vs naive is +11 points at p=0.07 — *suggestive, not significant*
at n=55. The honest claim is **comparable containment**, full stop.

**The differentiators are everything around containment.** At a 240-token
budget: supachunk-sent 80%, supachunk 76% vs sentence-window's 24% —
windows are token-hungry and collapse when budgets tighten. Tokens @800:
229 vs 635 for the same containment. Assembly misses: 0 (straddle-aware)
vs sentence-window's 3. Plus exact spans, source labels, cleaning, and the
synthetic isolation result (+20/-0, p<0.0001) showing the stitching
machinery does exactly what it claims on its failure modes.

**expand_to_budget is directionally consistent, still unproven.** +2/-0 on
dev, +1/-0 on holdout, best flow in both — but not significant anywhere
yet. It ships default-off.

**ID stability is content addressing, not magic.** A naive pipeline hashing
chunk text gets 6% re-embedding vs supachunk's 3–7%; positional identity
gets 97–100%.

**Positioning (supported today):** comparable containment to competent
context-expanding retrieval at roughly a third of the tokens, robust under
tight budgets, with exact spans, source labels, clean text and zero
assembly losses at the 800-token budget — on prose documentation. Claims
about pages, PDFs and answer quality wait for M6.2.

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

## Running the holdout

```bash
python benchmarks/download_holdout_corpus.py   # pinned Starlette docs (BSD-3)
SUPACHUNK_HOLDOUT=1 pytest benchmarks/test_holdout.py -s
```

Holdout discipline: run once per claim revision, record, never iterate
against it.
