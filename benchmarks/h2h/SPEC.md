# Head-to-Head Benchmark Gate: supachunk vs. Industry RAG Assembly Pipelines

Spec for implementation by a coding agent. Status: draft r1. Repo: `jeff-vincent/supachunk`, new package `benchmarks/h2h/`.

## 1. Purpose and decision rule

The existing benchmark compares supachunk against baselines the library author wrote (a LlamaIndex-style sentence window, a parent-document stand-in). This gate replaces those stand-ins with the real, vendor-maintained implementations, adds a public PDF benchmark with external gold, equalizes tuning effort, and fixes the decision rule before any test data is run.

The gate answers one question: **under matched conditions, does supachunk offer a better quality-per-token trade-off than the strongest widely used alternatives, and on which document types?**

### 1.1 Pre-registered claims

Terms: *containment* is the fraction of queries whose gold evidence appears in the context sent to the LLM (section 5). *Primary budget* is 800 tokens and *tight budget* is 240 tokens. *Non-inferior (NI)* means the lower bound of the 95% paired-bootstrap CI of the difference (supachunk minus competitor) exceeds -8 percentage points. *Superior* means a Holm-adjusted p < 0.05 and a CI lower bound above 0. "Best competitor" is the competitor with the highest containment on that corpus and budget, chosen on the same data (a conservative choice for supachunk).

| ID | Claim | Test |
| --- | --- | --- |
| C1 | Prose cost-efficiency | On TEST-PROSE at 800 tokens: supachunk containment is NI to the best competitor, and its mean tokens are at most 80% of that competitor's |
| C2 | Budget robustness | Area under the containment-vs-log2(budget) curve over budgets 120 to 1600 is NI to the best competitor's, and superior to the median competitor's |
| C3 | PDF containment | On the PDF test sets, supachunk is NI to Docling HybridChunker overall and superior on the `straddle` (cross-page) stratum |
| C4 | Page attribution | Page-attribution accuracy is NI to Docling HybridChunker, and every non-Docling arm is scored N/A or below supachunk |
| C5 | Answer quality | LLM-judged accuracy at 800 tokens is NI to the best competitor, and tokens per correct answer are lower |
| C6 | Operational (descriptive, ungated) | Re-embedding cost after edits, latency, index size |

### 1.2 Verdicts

- **GO-FULL:** C1 or C2 holds, and C3 and C5 hold.
- **GO-NARROW:** C1 or C2 holds but C3 or C5 fails. Publish only the claims that hold, and state which failed.
- **NO-GO (performance):** C1, C2 and C5 all fail, or any single arm dominates supachunk (higher containment and fewer tokens at both budgets, each Holm p < 0.05). Position supachunk as provenance and tooling and stop building retrieval-quality features.

The agent implements and reports verdicts mechanically. It does not interpret borderline results.

## 2. Systems under test (arms)

Exact versions are resolved at task T0, recorded in the lockfile and the results file. For every arm the agent verifies import paths and APIs against the vendor documentation for the pinned version, and records the documentation URL in `docs/arm_fidelity.md`. Import paths move: LangChain 1.0 relocated `langchain.retrievers` to `langchain_classic.retrievers`.

| Arm ID | System | Assembly mechanism | Embedded unit |
| --- | --- | --- | --- |
| `naive` | LangChain `RecursiveCharacterTextSplitter` | Top-k chunks, score-ordered join | Chunk |
| `li-window` | LlamaIndex `SentenceWindowNodeParser` + `MetadataReplacementPostProcessor` | Retrieved sentence replaced by its window | Sentence |
| `li-automerge` | LlamaIndex `HierarchicalNodeParser` + `AutoMergingRetriever` | Leaf hits merged into parents when enough siblings hit | Leaf chunk |
| `lc-parent` | LangChain `ParentDocumentRetriever` (`langchain_classic`; legacy in 1.x, still widely deployed) | Child hit returns its parent chunk or document | Child chunk |
| `docling-hybrid` | Docling parse + `HybridChunker`, embedding `contextualize(chunk)`, returning chunk text with heading context | Top-k hybrid chunks; pages from chunk provenance | Hybrid chunk |
| `neighbor` | In-house reference: top-k with ±1 stored neighbours, interval-merged | Kept for continuity; not an industry system | Chunk |
| `sc` | supachunk default `stitch()` | Span union, gap bridging, boundary snapping, labels, budget | Chunk |
| `sc+expand` | supachunk with `Policy(expand_to_budget=True)` | As above, plus paragraph expansion | Chunk |
| `sc-sent` | supachunk with sentence-granularity chunks | As `sc` | Sentence |
| `ctx-retrieval` (optional, env-gated) | Contextual Retrieval: an LLM writes a short context for each chunk, prepended before embedding | Top-k chunks | Chunk + generated context |
| `no-context` (control, E5 only) | No retrieval | Generator answers from parametric knowledge | n/a |

`docling-hybrid` runs only where Docling can parse the source (PDF, DOCX, HTML, Markdown). `ctx-retrieval` is reported with its indexing cost (LLM calls and tokens) beside its quality, because that cost is the point of comparison.

## 3. Parity contract

Only the assembly layer may differ between arms. The harness enforces each item below in code or tests.

| # | Variable | Rule |
| --- | --- | --- |
| 1 | Embeddings | A `CachedEmbedder` keyed by `(model_id, sha256(text))` serves every arm, so identical text gets identical vectors. Primary model: `MongoDB/voyage-4-nano` (continuity with prior results). Replication model: one open-weights model from a different family (E8). Query and passage prefixes follow one model profile for all arms. |
| 2 | Search | Exact cosine kNN. Competitor arms use their framework's in-memory vector store (LlamaIndex `SimpleVectorStore`, LangChain `InMemoryVectorStore`) with the `CachedEmbedder` wrapped as the framework's embedding class. The supachunk arm uses the harness `ExactIndex` and the in-memory `DocStore`. No ANN, no Docker. A unit test asserts every arm's top-k matches brute-force numpy on a fixed unit set, up to ties. |
| 3 | Tokenizer | `tiktoken` `cl100k_base` counts the exact rendered context string for every arm. The supachunk `Policy` token counter is set to the same function (the agent checks the `Policy` signature and adds the hook if it is missing). |
| 4 | Budget | Section 3.1. |
| 5 | Input condition | Section 3.2. |
| 6 | Tuning | Section 3.3. |
| 7 | Queries | Identical query text and order for every arm. |
| 8 | LLM | One generator model and one judge model for all arms (section 9). |
| 9 | Leakage | No arm sees gold queries or evidence at build time. The gold files are read only by `run.py`. |

### 3.1 Budget enforcement

Each arm's `retrieve()` returns the final rendered context for a given budget. Arms with native budget handling (supachunk) use it. Arms without it go through a shared `BudgetPacker` with two variants, and the variant is a tunable parameter chosen on DEV for every arm:

- `whole`: add passages in the arm's native rank order, skipping any that would overflow, until the budget is used.
- `truncate`: as `whole`, but cut the final passage at the last sentence boundary that fits.

The harness measures tokens on the string actually produced. Overflow is a failure: the context is cut at the budget before scoring, and the event is counted.

The rendering format (headers, separators, labels) belongs to each arm and counts against its budget. For competitors a `header` parameter (`none` or `doc`, a one-line document name) is part of the grid.

### 3.2 Input conditions

- **Condition B, as shipped (primary):** each arm receives the input its vendor's recommended path produces. For PDFs: pypdf text via LlamaIndex `PDFReader` or LangChain `PyPDFLoader` for the LlamaIndex and LangChain arms; Docling for `docling-hybrid`; Docling-typed items with the default cleaner for supachunk. For Markdown prose, conditions A and B are identical.
- **Condition A, matched input (decomposition, E3):** every arm receives identical cleaned per-page text from one shared `prepare_input()` (Docling typed items with furniture removed). This isolates assembly from parsing.

The gap between A and B per arm is reported as the parser effect.

### 3.3 Tuning parity

Each arm declares a parameter grid in `configs/arms/<arm>.yaml` with at most 24 configurations. The objective is mean containment at 800 tokens on DEV corpora, with ties broken by lower mean tokens. Tuning reads DEV only. The selected configuration is written to `configs/frozen_configs.json`, hashed, and committed before any TEST run. A second result set, **out of the box**, uses each vendor's documented defaults with no tuning (E9).

Starting grids (the agent may adjust the values before freezing, but not the cap):

- `naive`: chunk size {128, 256, 400} tokens, overlap {0, 15%}, k {3, 5, 8, 12}.
- `li-window`: window size {1, 2, 3, 5}, k {3, 5, 8, 12}, packer {whole, truncate}.
- `li-automerge`: chunk sizes {\[2048,512,128\], \[1024,256,64\]}, `simple_ratio_thresh` {0.3, 0.5, 0.7}, k {6, 12}.
- `lc-parent`: child {128, 256, 400}, parent {1024, 2000, full document}, k {3, 5, 8}.
- `docling-hybrid`: `max_tokens` {128, 256, 512}, `merge_peers` {true, false}, embedded text {raw, contextualized}, k {3, 5, 8, 12}.
- `sc` family: chunk size {128, 256, 400}, gap {100, 200, 400}, `relative_score_floor` {off, 0.90, 0.95}, `max_passages_per_doc` {off, 2}, `expand_to_budget` {false, true}, k {5, 8, 12}.

Where a full grid exceeds 24, the agent samples 24 configurations with a fixed seed and logs the sample.

## 4. Corpora and gold sets

| ID | Source | Format | Split | Target n | Use |
| --- | --- | --- | --- | --- | --- |
| `dev-fastapi` | FastAPI docs, tag 0.115.0 (existing) | Markdown | DEV | 55 | Tuning |
| `dev-starlette` | Starlette docs (existing; already used once as holdout, so it joins DEV) | Markdown | DEV | 26 | Tuning |
| `dev-pdf` | Existing arXiv and NIST PDFs | PDF | DEV | 18, extend to 40 | Tuning |
| `dev-synth` | Existing synthetic corpus | Text | DEV, diagnostic | 50 per seed | Failure-mode diagnostics only; excluded from every claim |
| `test-prose-a`, `test-prose-b` | Two documentation projects not used before. Defaults: Kubernetes concepts docs (CC BY 4.0) and the Rust Book (MIT/Apache-2.0), each pinned to a commit. The agent verifies the license before use. | Markdown | TEST | at least 120 each | C1, C2, C5 |
| `test-pdf-public` | FinanceBench open sample: 150 questions, 84 filing PDFs, evidence text and zero-indexed evidence page numbers supplied by the dataset | PDF | TEST | 150 | C3, C4, C5 |
| `test-pdf-inhouse` | New permissively licensed arXiv or government PDFs, two-column and with running headers, hyphenation and tables | PDF | TEST | at least 60, with at least 15 `straddle` | C3, C4 |
| `test-reserve` | Additional sealed items from the same sources | Mixed | RESERVE | at least 80 | Used only for a later claim revision (section 7) |

FinanceBench licensing is described inconsistently (the Hugging Face card says CC BY-NC 4.0; another summary says MIT-style). Treat it as non-commercial, download the PDFs with a script and do not redistribute them.

### 4.1 Gold schema

One JSON object per line:

```json
{"id": "k8s-0042", "corpus": "test-prose-a", "doc_id": "concepts/pods",
 "query": "...", "answer": "...",
 "evidence": [{"doc_id": "concepts/pods", "text": "verbatim span", "page": null}],
 "any_of": false, "strata": ["straddle"], "distractor_values": ["..."],
 "split": "test", "author": "llm+human", "reviewed": true}
```

`any_of: true` means any one evidence entry satisfies the query (used when boilerplate appears in several places). For FinanceBench the loader maps `evidence_text`, `evidence_page_num` and `answer` into this schema.

### 4.2 Strata

Tags are assigned by code, not by hand, wherever possible:

- `single`: evidence lies within one 256-token reference chunk.
- `straddle`: evidence crosses a boundary of the reference fixed-size chunking (256 tokens, no overlap) or, for PDFs, a page break.
- `multi-paragraph`: the answer needs two adjacent paragraphs.
- `table` and `list`: evidence lies inside a parser-typed table or list item.
- `distractor`: another place in the corpus holds a similar value (the query carries `distractor_values`).

All metrics are reported per stratum as well as overall.

### 4.3 Authoring protocol (human in the loop)

1. `gold_draft.py` samples passages and has an LLM propose a question, a short answer and a verbatim evidence span. The agent does not author gold itself.
2. `gold_review.py` is a CLI where Jeff accepts, edits or rejects every test item. Test items without `reviewed: true` are invalid.
3. Validators reject an item when the evidence is not found verbatim (folded) in the source, when the query shares a 6-gram with the evidence, or when the answer is longer than 25 words. They flag evidence that occurs more than once so it can be converted to `any_of`.
4. After review, `gold/SEALED.json` records the sha256 of every test gold file. Gold files are immutable from that point. Invalidating an item requires a written reason decided without looking at any arm's output.

## 5. Metrics

| ID | Metric | Definition |
| --- | --- | --- |
| M1 | Strict containment | Folded evidence text appears in the final context (`scoring.fold` from the existing harness). With `any_of`, any entry suffices |
| M2 | Soft coverage | At least 80% of the evidence's alphanumeric tokens appear within a single passage. Used for table-heavy evidence (FinanceBench), where linearization differs between parsers |
| M3 | Tokens | `tiktoken` count of the final context |
| M4 | Assembly loss | Evidence was retrieved (straddle-aware rule from `scoring.py`) but absent from the final context |
| M5 | Retrieval miss | Evidence was never retrieved |
| M6 | Distractor exposure | A `distractor_values` entry appears in the context. Reported on the `distractor` stratum |
| M7 | Page-attribution accuracy | Among passages that satisfy M2 for a query, the fraction whose reported pages include the gold page. N/A for arms without page metadata |
| M8 | Judged answer accuracy | Section 9 |
| M9 | Tokens per correct answer | Total context tokens divided by the number of correct answers |
| M10 | Re-embed fraction | Fraction of chunks whose embedded text is new after a deterministic edit (insert a paragraph at the top, middle and end of at least 20 documents). Reported under native identity and under content-hash identity |
| M11 | Latency and size | Ingest time, query-assembly p50/p95 excluding embedding, index bytes per chunk |

The containment-vs-budget curve is evaluated at budgets {120, 240, 480, 800, 1600}. Its area is computed over log2(budget) from 120 to 1600, using trapezoids.

## 6. Statistics

- **Unit and pairing.** The query is the unit. All arms see the same queries, so comparisons are paired.
- **Binary outcomes.** Exact McNemar on discordant pairs, as in `stats.py`.
- **Confidence intervals.** Paired bootstrap, 10,000 resamples, fixed seed, **resampling documents** rather than queries because queries from one document are correlated. Used for containment differences, token ratios and curve areas.
- **Multiplicity.** Holm correction over the family (supachunk-best vs each competitor) for each claim.
- **Margin.** NI margin is 8 percentage points. With about 150 queries and a 15% discordance rate, the 95% CI half-width is roughly 6 points, so a tighter margin cannot be established with this sample. The harness prints the minimum detectable effect from simulation before the TEST run.
- **Claim language.** The report generator picks wording from the CI: "superior" (CI above 0 after Holm), "non-inferior (8 pp)", or "inconclusive". Prose in the report may not exceed the generated wording.

## 7. Protocol phases and sealing

| Phase | Allowed | Output |
| --- | --- | --- |
| P0 Build | Implement and unit-test the harness (tasks T0 to T9) | Passing harness tests |
| P1 DEV exploration | Run anything on DEV | Free-form |
| P2 Tune | `tune.py` per arm, at most 24 configs, DEV only | `frozen_configs.json` |
| P3 Freeze and seal | Commit `protocol.yaml`, frozen configs, `SEALED.json`, lockfile; tag `h2h-prereg-r1` | The pre-registration |
| P4 TEST run | `run.py test`, exactly once per revision. It refuses to run if the tag is missing, if gold hashes differ from `SEALED.json`, or if results for this revision already exist | `results/test_r1/` (immutable) |
| P5 Report | `report.py` generates tables, curves, per-stratum results and the verdict | `REPORT_r1.md` |

A bug fix after P4 starts revision r2: new tag, and the RESERVE split becomes the TEST set. Revision r1 results stay published.

## 8. Experiments

All experiments use frozen configs except E9. Budgets are {120, 240, 480, 800, 1600} unless stated.

| ID | Experiment | Arms | Corpora | Feeds |
| --- | --- | --- | --- | --- |
| E1 | Prose headline, condition A = B | All except `no-context` | `test-prose-a`, `test-prose-b` | C1, C2 |
| E2 | PDF headline, condition B (as shipped) | All arms that can parse the source | `test-pdf-public`, `test-pdf-inhouse` | C3, C4 |
| E3 | PDF decomposition, condition A (matched input), plus the A-minus-B parser effect per arm | Same as E2 | Same as E2 | Descriptive |
| E4 | Retrieval-stage axis: add an open-weights cross-encoder reranker (pinned) over the top 3k candidates before each arm's assembly | Top three arms by E1 plus `sc` | Prose and PDF | Descriptive |
| E5 | Answer accuracy (section 9) at 800 tokens for all arms, and at 240 tokens for the top three competitors plus `sc` family | All, plus `no-context` | All TEST | C5 |
| E6 | Edit stability (M10) | All arms | 20 documents from DEV | C6 |
| E7 | Scale and latency: 1,000-document corpus and one 300-page document, 60 hits | All arms | Synthetic | C6 |
| E8 | Embedding replication: repeat E1 with the second embedding model | All except `no-context` | Prose | Robustness check; a changed verdict is reported |
| E9 | Out of the box: vendor defaults, no tuning | All competitors plus `sc` defaults | Prose and PDF | Descriptive |
| E10 | Optional: `ctx-retrieval` arm with indexing cost (LLM calls, tokens, seconds) | `ctx-retrieval` vs best arm | Prose | Descriptive |

## 9. Answer-accuracy protocol (E5)

- **Generator.** One fixed model, temperature 0, at most 200 output tokens. The prompt (`prompts/generate.md`) says to answer only from the context and to reply "not found" if the context lacks the answer.
- **Judge.** A different model family from the generator, temperature 0. The judge sees only the question, the gold answer and the generated answer, never the context. It returns `correct` or `incorrect` with a one-line reason. Numeric answers count as correct when equal after rounding to the precision stated in the gold answer, or within 1% relative. A "not found" reply is incorrect.
- **Caching and limits.** Every call is cached in SQLite keyed by `(role, model_id, sha256(prompt))`. `run.py plan` prints the number of calls it would make before any spending. `H2H_MAX_LLM_CALLS` and `H2H_MAX_LLM_USD` abort the run when exceeded.
- **Human audit.** Jeff labels 100 randomly sampled (question, answer) pairs blind to arm. The report shows Cohen's kappa against the judge. If kappa is below 0.7, the judge prompt is revised on DEV only and the audit repeats.
- **Contamination control.** The `no-context` arm measures how much the generator already knows about these public corpora. Accuracy is reported raw and as the difference from `no-context`.
- **Analysis.** Per-query binary outcomes, analyzed as in section 6.

## 10. Architecture and interfaces

```
benchmarks/h2h/
  README.md  docs/arm_fidelity.md
  configs/
    protocol.yaml            # budgets, margin, alpha, seeds, tokenizer
    arms/<arm>.yaml          # defaults + grid (<= 24 configs)
    corpora/<id>.yaml        # pinned source, license, split, loader
    frozen_configs.json      # written by tune.py
  gold/<corpus>.jsonl  gold/SEALED.json
  prompts/generate.md  prompts/judge.md
  h2h/
    types.py  tokens.py  embed.py  index.py  packing.py
    gold.py  strata.py  metrics.py  stats.py  judge.py
    corpora/   (markdown.py, pdf.py, financebench.py)
    arms/      (base.py, naive.py, neighbor.py, supachunk_arm.py,
                li_window.py, li_automerge.py, lc_parent.py,
                docling_hybrid.py, ctx_retrieval.py, no_context.py)
    tune.py  run.py  report.py
  tests/       # harness unit tests: no network, no models
  results/     # env.json, tune/, test_r1/ (immutable after the run)
```

```python
@dataclass(frozen=True)
class Passage:
    text: str
    doc_id: str
    pages: tuple[int, ...] | None = None  # zero-indexed PDF pages
    section: str | None = None


@dataclass(frozen=True)
class RetrievedUnit:
    doc_id: str
    text: str
    locator: tuple[int, int] | int  # span or sequence number
    score: float


@dataclass
class ArmResult:
    context: str  # exactly what is sent to the LLM; the only string tokenized
    passages: list[Passage]  # for soft coverage and page attribution
    retrieved: list[RetrievedUnit]  # for assembly-loss and retrieval-miss attribution
    timings: dict[str, float]


class Arm(Protocol):
    id: str

    def build(self, corpus: PreparedCorpus, embedder: Embedder, params: dict) -> BuildStats: ...
    def retrieve(self, query: str, budget_tokens: int) -> ArmResult: ...
```

Rules: `retrieve` is deterministic for a fixed build. Page numbers are zero-indexed everywhere in the harness, so adapters convert (Docling provenance is one-indexed). Metrics, packer and stats code contain no arm-specific branches. `PreparedCorpus` exposes each source document as raw per-page text (pypdf), Docling typed items (disk-cached), or Markdown, so every arm can take its condition-B input from it.

## 11. Implementation plan

Tasks run in order. Each has acceptance criteria that tests or commands can check.

| Task | Scope | Acceptance |
| --- | --- | --- |
| T0 | Scaffold `benchmarks/h2h/`; add a `h2h` dependency group with exact pins and a lockfile; lint and type-check the harness; `run.py env` writes `results/env.json` | Fresh clone: sync the group, run `pytest benchmarks/h2h/tests`, all green; env file lists every pinned version |
| T1 | `types`, `tokens` (tiktoken), `CachedEmbedder`, `ExactIndex` | Cache hit and miss tests; `ExactIndex` equals numpy brute force on random data; golden token counts |
| T2 | Corpus loaders: Markdown docs (existing), PDF (pypdf pages plus Docling items, disk-cached), FinanceBench downloader and field mapper | Fixture-PDF tests; FinanceBench dry run reports question and PDF counts, and the share of gold evidence found in each parser's text for its evidence page |
| T3 | Gold tooling: schema validator, 6-gram leakage check, `any_of` duplicate detection, strata tagger, `gold_draft.py`, `gold_review.py`, SEALED hashing | Tests with crafted invalid items; the review CLI is resumable |
| T4 | `BudgetPacker` and metrics M1 to M7 and M9 | Golden tests including straddle, page-break, `any_of`, overflow and page-attribution cases |
| T5 | Port `naive` (LangChain recursive splitter), `neighbor`, `sc`, `sc+expand`, `sc-sent` to the `Arm` protocol | On `dev-fastapi`, no budget overflow, and `sc` is at or above `naive` in containment; deviations from the earlier README numbers are explained |
| T6 | Competitor arms: `li-window`, `li-automerge`, `lc-parent`, `docling-hybrid`, each with a section in `arm_fidelity.md` | Toy three-document tests prove the vendor class is used and behaves as documented: the window replaces its sentence, auto-merge promotes a parent when the sibling ratio is met, the parent retriever returns parent text, the hybrid chunker respects `max_tokens` and exposes pages. Each arm runs end to end on `dev-fastapi` |
| T7 | Stats: document-clustered paired bootstrap, Holm, curve area, minimum-detectable-effect simulation (reusing `stats.py`) | Known-answer tests: identical outcomes give a zero-width CI at 0; Holm matches hand-computed adjusted p-values |
| T8 | `tune.py` and the `run.py test` guard | Guard tests: refuses a missing tag, a gold-hash mismatch, or a second run for the same revision |
| T9 | `report.py`: tables, containment-vs-tokens curves, per-stratum results, verdict logic from section 1, claim-wording generator | Verdict tests on synthetic fixtures covering GO-FULL, GO-NARROW, NO-GO and the domination rule |
| T10 | Judge pipeline: generate, judge, cache, `plan`, spend caps, audit sampler and kappa | Mocked-LLM tests; second run makes zero new calls |
| T11 | Secondary experiments E3, E4, E6 to E9, and optional E10 | Each produces a table in `results/`; E10 is skipped unless enabled |
| T12 | CI runs harness unit tests only; document manual full-run commands in `benchmarks/h2h/README.md` | CI green without network access or model downloads |
| T13 | End-to-end DEV dry run at small n, recording runtime and LLM-call estimates; then P2 tuning | `plan` output reviewed by Jeff before any LLM spend |

## 12. Integrity rules for the implementing agent

1. Do not open TEST gold or TEST results before P4. Gold hashes are checked, not read.
2. No arm-specific code outside the `Arm` interface. No tuning outside the declared grids.
3. Record every deviation from vendor documentation in `arm_fidelity.md` and have Jeff review it before the freeze.
4. If a competitor scores suspiciously low on DEV (for example, below `naive`), look for an integration bug before tuning. Checklist: is the shared embedder wired in, is search exact, is the budget applied, are page indices converted. Record what was found.
5. Do not change a metric or scorer after DEV exploration ends without a written rationale made before TEST. The earlier folded-metric change, made after a p-value was seen, is the precedent for why.
6. Every number in a report is produced by `report.py`. Prose may not state a result the generated wording does not support.
7. Publish configs, code and (where licenses permit) gold with the report. Optionally invite an outside review of the arm configs before P3.

## 13. Threats to validity

- **Author bias.** The supachunk author wrote the competitor integrations. Mitigations: arm-fidelity documents, an out-of-the-box result set, public configs, and a pre-freeze review.
- **Self-authored gold.** In-house gold comes from LLM drafts that a human reviews. FinanceBench is the external check.
- **Metric limits.** Containment shows evidence arrived, not that answers are right; E5 addresses this. FinanceBench is numeric and table-heavy, so parsers dominate its results; M2 and the A-vs-B decomposition separate that effect.
- **Public-corpus contamination.** Generators may already know these docs; the `no-context` control measures it.
- **Vendor defaults.** Defaults may assume larger contexts or different models. The tuned and out-of-the-box result sets both appear.
- **Legacy status.** LangChain's `ParentDocumentRetriever` is in `langchain_classic`. It stays as the pattern's reference implementation and is labelled legacy in reports.
- **Cost and time.** Docling on long filings can take hours. Conversions are disk-cached and run once.
- **Sample size.** The 8-point margin and the printed minimum detectable effect state what the sample can support. A verdict of "inconclusive" is a valid result.

## 14. Defaults and decisions needed

The agent proceeds with these defaults unless Jeff changes them.

| Decision | Default |
| --- | --- |
| TEST prose corpora | Kubernetes concepts docs and the Rust Book, pinned to commits, licenses verified |
| Generator and judge | A small, fast generator and a stronger judge from a different model family; Jeff pins both model IDs |
| LLM spend cap | Set from the `plan` output before any E5 run |
| Replication embedding model | An open-weights model from a different family, pinned (for example `BAAI/bge-base-en-v1.5`; verify availability) |
| Reranker for E4 | An open-weights cross-encoder, pinned |
| `ctx-retrieval` arm (E10) | Off |
| Human review load | About 240 prose items plus about 60 in-house PDF items, reviewed in `gold_review.py` |

What this gate can conclude: whether supachunk's token savings and provenance cost anything in containment or answer quality against the real alternatives, and whether its PDF page handling beats Docling's own chunking. Both a clear win and a clean "no performance case" are acceptable outcomes.

---

## Amendments (r1.1, 2026-12-12 — pre-freeze review fixes; recorded before any TEST data)

1. **Prose primary estimand (review item 1).** The review-sampled prose gold
   carries ~44% straddle items against a ~9.8% natural prevalence measured on
   the full candidate pools (k8s 537/5,634; Rust 412/4,078). Pooled prose
   containment for C1/C2 is therefore **post-stratified** to natural
   prevalence (weights: straddle 0.098, single 0.902), and the straddle
   stratum is always reported separately. The `straddle` tag remains defined
   against the fixed 256-token reference chunking — a corpus property, not an
   arm property — and this caveat is restated wherever the stratum is used.
2. **Claim arm.** Claims C1–C5 are evaluated for arm `sc` only; `sc+expand`
   and `sc-sent` are reported descriptively. One tuned configuration per arm,
   same search procedure and evaluation budget for every arm (a defaults-
   anchored one-factor sweep plus seeded fill, 24 evaluations each).
3. **Verdict table completion (review).** The case where neither C1 nor C2
   holds but not all of {C1, C2, C5} fail is **INCONCLUSIVE**: no GO claim is
   published, no NO-GO positioning change is forced, and the decision defers
   to a revision with the RESERVE split. "Inferior" (CI entirely below the
   margin) is added to the claim wording so a clear loss is named.
4. **Guard hardening (review item 2).** `run.py test` additionally requires
   the pre-registration tag to equal HEAD with a clean tree, records the sha
   in the results, and writes a completion tag (`h2h-ran-<rev>`) so deleting
   the gitignored results directory cannot re-arm the run.
5. **Judge (review item 4).** Judge default is `claude-sonnet-5-5` (newer and
   stronger than the generator `claude-haiku-5-5`). All primary roles are
   Anthropic by owner decision — a same-family deviation from section 9; the
   mitigation is a **cross-vendor judge over the 100-pair audit sample**,
   wired 2026-12-12: `gpt-5.4-mini-2026-03-17` (pinned snapshot, verified
   against the OpenAI models API and smoke-tested) re-judges the audit rows
   through the identical prompt and rules; agreement and kappa against the
   primary judge are reported beside the human-audit kappa. Unparseable judge
   replies are retried once and otherwise scored incorrect with their rate
   reported.
6. **MDE honesty (review).** The minimum-detectable-effect simulation accepts
   a document design effect (cluster size, ICC); the pre-run print uses the
   real per-corpus clustering. The C3 straddle test (37 queries over 22
   documents) is expected to be underpowered; "inconclusive" is the honest
   anticipated outcome there.
7. **RESERVE split.** Drafted and sealed alongside TEST gold (>= 80 items,
   disjoint candidates), reserved for revision r2.

## Amendments (r1.2, 2026-12-12 — second review round; recorded before any TEST data)

8. **Verdict wiring (review item 1, blocking).** `h2h/claims.py` assembles
   `ClaimInputs` from the run's per-query records — C1 (weighted containment
   vs the best competitor + token ratio), C2 (weighted budget-curve areas vs
   best and median competitor, doc-clustered bootstrap), C3 (PDF overall +
   straddle stratum vs docling-hybrid), C4 (paired page-attribution rates,
   non-Docling N/A-or-below check), C5 (judge results when present), and the
   domination rule at both prose budgets. `cmd_test` runs records -> claims ->
   verdict -> `REPORT_<rev>.md` in one mechanical pass; the same path runs in
   the DEV dry run and against synthetic fixtures in tests. Nothing is
   written after the tag.
9. **Weighted inference (review item 2).** The post-stratified estimand now
   carries through to inference: C1/C2 and the domination rule use a weighted
   paired bootstrap (documents resampled, per-query stratum weights, p from
   the bootstrap distribution, Holm across the competitor family).
   Unweighted McNemars remain descriptive. Caveat made explicit: "natural
   prevalence" is prevalence among prep-filtered candidate sentences, not
   among real user questions.
10. **Input pinning (review item 3).** `run.py freeze-inputs` (P3) hashes
    every gitignored TEST input — normalized prose corpora, in-house page
    texts, the 22 selected PDFs, the FinanceBench questions file and the 84
    referenced filings — into the committed `configs/inputs_manifest.json`;
    the P4 guard verifies every hash and refuses unfrozen extras. Docling
    caches are excluded as derived from pinned sources and pinned parser
    versions.
11. **Public-index contamination (review item 4).** The test-pdf-public
    corpus loads exactly the 84 referenced filings by doc id; the directory
    also holds the 50 unreferenced in-house source filings, which must never
    enter the public index.
12. **Tuning coverage visibility (review item 5).** `tune_arm` records the
    best-so-far trajectory against evaluation count, grid size, coverage and
    a `still_rising` flag (improvement in the final quarter of the budget),
    all reported per arm — a 24/324 sc search that is still climbing is
    visible, not hidden behind a single winner.
13. **RESERVE straddles (review item 6).** 36 cross-page straddle drafts
    added to the RESERVE split (disjoint ids), so revision r2 can retest
    C3's straddle claim.
14. **C5 audit gates (review item 7).** Pre-registered: C5 cannot hold unless
    the human-audit kappa >= 0.7 AND the cross-vendor-judge kappa >= 0.7 on
    the 100-pair audit sample; a failed or missing gate is named in the
    claim wording.

## Amendments (r1.3, 2026-12-12 — run-execution decisions; recorded before the P3 tag)

15. **Owner review-waiver for r1 TEST gold (deviation from 4.3).** The owner
    directed the run to proceed without the per-item human review of the 511
    TEST drafts. They are sealed `reviewed=true` with
    `author="llm+validators (owner-waived per-item review, r1)"` so the
    waiver is machine-readable in every record. All validator gates
    (verbatim/page-anchored evidence, 6-gram leakage, answer length) still
    hold for every item. Consequence: gold-quality risk is carried by r1 and
    named in the report's threats section; a revision r2 must draw from the
    sealed RESERVE under full per-item review.
16. **E5 is a second pass over the sealed run's own contexts.** `run.py e5`
    reads `contexts.jsonl` written by the sealed TEST run (budget 800, every
    arm, plus the no-context contamination control), generates and judges
    answers, writes the judge artifacts next to the run, and re-renders the
    report with C5. Containment records are never touched; re-rendering
    changes no C1–C4 numbers.
17. **C5 scope and PENDING semantics.** The C5 comparison is the prose pool
    under the C1 stratum weights; PDF accuracy is descriptive. Until the
    human audit labels exist, C5 is reported as **PENDING** (`holds=None`):
    it cannot support GO, and it does not count as a failed gate toward
    NO-GO. The report names the pending state and amendment 14's kappa gates
    apply unchanged once labels exist.
18. **sc-family tuning identity.** The sc variants share `sc.yaml`;
    `expand_to_budget` is each variant's identity (sc+expand = always true)
    and is pinned per variant rather than tuned, so sc's tuned winner cannot
    silently become sc+expand. The effective sc grid is therefore 162; the
    uniform min(24, |grid|) evaluation budget (amendment 12) is unchanged.
19. **Aborted first start of the sealed run (orchestration fix, tag
    re-pointed).** The first start of `test --revision r1` (under tag commit
    `6d234bb`) crashed while *building* the test-prose-a indexes:
    docling-hybrid parses `PreparedDoc.source_path` itself, and the TEST
    prose docs — constructed from the hash-pinned normalized jsonl — carried
    no source file (the DEV dry-run masked this because DEV docs are real
    `.md` files on disk). **No records, claims, judgements or reports were
    produced** (`results/test_r1/` was never created; no completion tag), so
    no TEST outcome was observed. Fix: materialize each normalized prose doc
    to `benchmarks/data/prose_prep/materialized/<corpus>/<doc_id>.md`
    (byte-derived from the frozen jsonl, idempotent, change-only writes) and
    set it as `source_path`. The `h2h-prereg-r1` tag was re-pointed to the
    fix commit; the superseded sha is recorded here for the audit trail.
20. **Aborted second start of the sealed run (MPS out-of-memory; embedder
    robustness fix, tag re-pointed).** The second start (tag commit
    `5c40e75`) completed both prose groups, then crashed with an MPS GPU
    out-of-memory while embedding the PDF corpora (long 10-K passages at
    batch 16). **No PDF records, claims, judgements or reports were
    produced.** Fix: the encoder now halves its batch size on OOM (floor 1,
    MPS cache cleared between retries; start size `H2H_EMBED_BATCH`, default
    16). Every vector computed before the crash persists in the shared
    embed cache keyed by (model, role, sha256(text)), so the restarted run
    reuses them and the prose groups reproduce from identical vectors.
    Caveat recorded: batch size can in principle perturb float accumulation
    for *newly* embedded texts at ~1e-7; no metric thresholds are near that
    scale. The `h2h-prereg-r1` tag was re-pointed to the fix commit; the
    superseded sha is recorded here for the audit trail.
