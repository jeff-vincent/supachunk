# Benchmarks: supachunk against serious baselines

Comparative benchmarks designed to let supachunk both shine and lose. The
same corpora and queries run through seven flows; only the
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

Four corpora:

- **Synthetic** (`corpus.py`): 10 docs × 5 designed query categories
  (`midsentence`, `bridge`, neutral `control`, adversarial `footnote`,
  `crosspage`), plus furniture, hyphenation artifacts, duplicated safety
  warnings and shared boilerplate. Multi-seed variance in `test_variance.py`.
- **Real (dev)** (`test_real_corpus.py`): pinned FastAPI documentation (MIT,
  tag 0.115.0 via `download_real_corpus.py`, 12 files) with **55**
  hand-written gold queries whose answers are verbatim substrings
  (`real_gold.jsonl`). Misses are attributed to retrieval vs assembly. No
  win is asserted for any flow here — numbers are recorded.
- **Holdout** (`test_holdout.py`): pinned Starlette documentation (BSD-3,
  n=26), env-gated, a no-regression check only.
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
REAL @800 (n=55)              71%       —       85%        84%         84%        84%         89%
REAL @240 (n=55)              71%       —       78%        24%         78%        80%         80%
REAL mean tokens @800         123       —       282        635         233        208         758
REAL misses @800 (retr/asm)  16/0       —       8/0        6/3         9/0        8/1         6/0
HOLDOUT @800 (n=26)           85%       —       92%        92%         92%        88%         96%
HOLDOUT @240 (n=26)           85%       —       77%        54%         85%        73%         85%
(HOLDOUT rows predate the folded metric; the next holdout run belongs to
 the next claim revision and will re-measure.)

paired McNemar @800 (real, n=55, folded metric):
  supachunk vs baseline        +8/-1  p=0.039  significant
  supachunk vs neighbor        +0/-1  p=1.000  comparable
  supachunk vs sentence-window +5/-5  p=1.000  comparable
  supachunk+expand vs supachunk +3/-0 p=0.250  comparable
  synthetic supachunk vs cleaned-baseline +20/-0  p<0.0001  significant
HOLDOUT McNemar: supachunk vs baseline +2/-0 p=0.500; expand vs supachunk
  +1/-0 p=1.000 — underpowered at n=26 by construction; the holdout is a
  no-regression check, not evidence.
HOLDOUT floor=0.95: 88% vs 92% unfloored (one query) -> no detectable loss

PDF gate (Docling-parsed, page-anchored gold, n=18, 2 cross-page straddles;
folded containment — see measurement rules):
                           baseline  cleaned  neighbor  sent-window  supachunk
PDF @800                      28%      44%      56%        39%         56%
PDF @240                      28%      44%      44%        11%         50%
PDF straddles (n=2)           0/2      1/2      0/2        0/2         1/2
PDF furniture leaks             0        0        1          6           0
PDF mean tokens @800          122      105      341        707         281
PDF misses (retr/assembly)   12/1     10/0      8/0        9/2         8/0
PDF McNemar: pipeline (supachunk vs naive) +5/-0 p=0.062 comparable;
  parser effect +3/-0 p=0.250; layer effect +2/-0 p=0.500 (n=18, underpowered)
PDF page-label accuracy: 9/10 evidence-carrying passages report the gold page
PDF furniture: 330 items typed by Docling, 100% removed at ingest
PDF evidence audit: of 18 gold phrases, pypdf's raw text contains 16 after
  folding; the only 2 truly absent are the cross-page straddles, where
  interleaved furniture breaks the sentence.
wrong-doc value confusion (synthetic): naive 38%  sent-window 48%  supachunk 56%  supa-sent 42%  expand 70%
re-embed after top edit: positional 100%  content-hash-naive 6%  supachunk 3%
stitch p95 @1k docs: 0.09ms (memory), 0.32ms (SQLite)
```

## Measurement rules (M6.1)

- **Containment is folded** (`scoring.fold`): ligatures, NFKC, line-break
  de-hyphenation and whitespace are normalized on both sides, because
  parsers disagree about encodings (pypdf emits `ﬁ` and `trans- formations`
  where Docling emits `fi` and `transformations`) and penalizing a flow for
  its parser's encoding choices is a metric artifact. An evidence audit on
  the PDF gold set found 6 of the naive flow's misses were such artifacts
  before folding.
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

**After fairness fixes, the real-corpus flows converge — but the naive gap
is now significant.** Competent neighbor expansion and sentence-window
dedupe sit at 84–85% @800 with supachunk at 84%; under the folded metric
supachunk vs naive is +8/−1 at **p=0.039, significant**, while every
flow-vs-flow comparison among the expanding approaches stays comparable
(vs neighbor the discordants are +0/−1). The claim versus competitors is
**comparable containment**, full stop; the claim versus naive pipelines is
now a tested +13.

**The token story is real but narrowest where it matters.** Against
window-based retrieval: 229 vs 635 tokens (~1/3) at equal containment, and
sentence-window degrades sharply under tight budgets (24% dev / 54%
holdout at 240 tokens). Against neighbor expansion — the realistic
small-to-big stand-in — the saving is modest (~20%: 229 vs 285) and the
tight-budget dev result is a tie (76/76; holdout reads 85 vs 77, two
queries, underpowered). supachunk-sent's dev advantage at 240 tokens (80%)
did **not** replicate on the holdout (73%), so no claim rests on it.

**Assembly losses, per flow, at the 800-token budget (straddle-aware):**
supachunk 0, supachunk+expand 0, supachunk-sent 1, sentence-window 3,
neighbor 0, baseline 0. "Zero assembly losses" is a supachunk/+expand
property at this budget, not a family property.

**expand_to_budget is directionally consistent, still unproven.** +2/-0 on
dev, +1/-0 on holdout, best flow in both — but not significant anywhere
yet. It ships default-off.

**Against the cheapest flow, supachunk is the costlier option.** Naive uses
the fewest tokens of all (122); supachunk spends ~2× that (229) for +11
points at p=0.07, and under a 240-token budget it has no real advantage
over naive (dev +3, holdout 85/85 tie). "Fewer tokens" is true only
against the expanding retrievers — weigh accordingly.

**Confusion is measured only on the synthetic corpus**, where the
distractors were planted; real-corpus confusion and its effect on answers
are unmeasured until the accuracy gate (M6.2).

**The holdout is a no-regression check, not evidence.** n=26 means ~4
points per query and naive scores 85%, leaving little headroom; a corpus
where the baseline struggles (the PDF gate) would be more informative.
It is also **spent for this claim revision** — it validated the floor and
retired the supachunk-sent tight-budget claim; any further tuning against
it would break the discipline rule, so the next run requires the next
claim revision.

**ID stability is content addressing, not magic.** A naive pipeline hashing
chunk text gets 6% re-embedding vs supachunk's 3–7%; positional identity
gets 97–100%.

**The PDF gate's apparent win was mostly a metric artifact — and the real
signal is narrower and more interesting.** Before folding, "Docling +
supachunk beats pypdf + naive chunks" read +6/−0 at p=0.031; the evidence
audit showed 6 of naive's misses were ligature/hyphenation artifacts, and
folding both sides moved the comparison to +5/−0 at p=0.062 — suggestive,
not significant at n=18, with roughly half the directional gap from the
parser (22→44 unfolded; +3/−0 p=0.25 folded) and a +2/−0 layer effect on
top. Neighbor expansion ties supachunk at 56%. What genuinely failed in
raw pypdf text: the two **cross-page straddles**, where interleaved
furniture breaks the sentence — the only gold phrases truly absent. The
furniture cleaner demonstrably works (330/330 typed items removed) but
furniture *leakage into contexts* did not differentiate flows here; its
measured harm is breaking cross-page evidence at extraction time. Page
labels: 9/10 — though page tagging for non-straddling chunks is cheap for
any page-wise loader; the supachunk-specific part (chunks crossing pages)
rests on n=2 and is untested. Next increment, recorded in the spec: a
Docling-native `HybridChunker` baseline (the comparison that matters),
≥50 PDF queries with ≥10 straddles, then the accuracy gate.

**Positioning (supported today):** on prose documentation, a significant
containment gain over naive pipelines (+13, p=0.039) and comparable
containment to competent context-expanding retrieval, with roughly a third
of the tokens of window-based retrieval and a modest (~20%) reduction
against neighbor expansion; graceful degradation under tight budgets where
window-based retrieval collapses; exact spans, source labels, clean text;
zero assembly losses for supachunk/+expand at the 800-token budget. On
PDFs, nothing is claimed yet: the pipeline-level direction is suggestive
(p=0.062, n=18) and the cross-page/furniture story rests on two queries.
Answer-quality claims wait for the accuracy gate.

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
6. **Open (P2 evidence):** footnote-held values sit at ~30% parity for
   every flow (n=10/category); only typed footnote links can fix this.
7. **Open:** content-normalizing splitters (dropped commas, bullet prefixes,
   rejoined hyphenation, ellipsis truncation) fail loudly rather than align;
   widening the fuzzy fallback is a candidate improvement.
8. **Run, verdict pending power:** the Docling PDF gate ran (n=18,
   page-anchored gold, two straddles). After the folded-metric fix the
   pipeline-level direction is suggestive (p=0.062), neighbor ties
   supachunk, and the genuine naive failures are the two cross-page
   straddles broken by interleaved furniture. Needed before any PDF claim:
   a Docling-native `HybridChunker` baseline, ≥50 queries with ≥10
   straddles.
9. **Fixed (metric):** six of naive's PDF misses were ligature/hyphenation
   artifacts; containment now folds encodings on both sides
   (`scoring.fold`).
10. **Not yet measured:** containment proves the evidence reached the
    context, not that a model answers correctly from it; an LLM-judged
    end-to-end accuracy metric is future work.

## Running the holdout

```bash
python benchmarks/download_holdout_corpus.py   # pinned Starlette docs (BSD-3)
SUPACHUNK_HOLDOUT=1 pytest benchmarks/test_holdout.py -s
```

Holdout discipline: run once per claim revision, record, never iterate
against it.
