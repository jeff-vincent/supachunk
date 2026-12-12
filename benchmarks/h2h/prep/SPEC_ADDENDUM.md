# H2H spec addendum: findings from data prep (2026-12-11)

Apply on top of the H2H Benchmark Gate Spec r1. Each item gives the finding, the required change, and how to check it. Numbers come from `data/` and `scripts/` in this bundle; every script is re-runnable.

## A1. BLOCKING: the default cleaner destroys genuine hyphens

**Finding.** `src/supachunk/cleaning.py` line 74 defines `_LINE_BREAK_HYPHEN = (?<=\w)-[ \t]*\n[ \t]*(?=\w)`. It runs unconditionally whenever `dehyphenate_line_breaks=True`, which is the default, under a comment that calls the defaults "always safe". "forward-\nlooking" becomes "forwardlooking".

In the 84 FinanceBench PDFs there are 1,780 end-of-line hyphens (2.49 per 1,000 lines). Auto-labelling against the same document's own vocabulary (`scripts/label_hyphens.py`) gives:

| Label | Count | Share | Meaning |
|---|---|---|---|
| hard | 1,329 | 74.7% | hyphenated form appears elsewhere inside a line, joined form never does (forward-looking, year-on-year, stock-based, tax-related) |
| soft | 24 | 1.3% | joined form appears elsewhere, hyphenated form never does |
| ambiguous | 60 | 3.4% | both forms appear |
| unknown | 367 | 20.6% | neither form appears elsewhere |

The current rule is wrong for at least 75% of these. It contradicts spec section 7 requirement 1 ("conservative"), the over-deletion risk in section 11 of the product spec, and the cleaning-report guarantee.

**Caveat.** SEC filings are HTML rendered to PDF, which wraps at existing hyphens and never inserts soft hyphens, so this corpus overstates the hard share. LaTeX two-column papers (the ACL candidates) hyphenate softly often. The fix must handle both, and the labels are silver (derived from a heuristic), so Jeff should spot-check 30.

**Required change.**
- Replace the boolean with `dehyphenate: Literal["off", "conservative", "aggressive"] = "conservative"`.
- `conservative`: at a line-break hyphen between alphabetic fragments, join without the hyphen only if the joined word is attested in the document vocabulary (at least one occurrence that this join did not produce) or in an optional wordlist, AND the hyphenated form is not attested inside a line elsewhere. Otherwise keep the hyphen and remove only the newline ("forward-looking"). Unknown and ambiguous cases keep the hyphen.
- `aggressive`: the current behavior.
- The vocabulary pass belongs in `build_canonical`, which sees every item (same place as repeated-header detection). The per-item `default_cleaner` receives the vocabulary as an optional argument.
- Report counters: `dehyphenation.joined` and `dehyphenation.kept`.

**Acceptance.**
- `fixtures/hyphen_labeled_sample.json` (240 items, 60 per label): `conservative` keeps every hard, ambiguous and unknown item and joins the soft items.
- Unit cases: "co-\ndefendants" where "co-defendants" appears inline is kept; "transfor-\nmation" where "transformation" appears elsewhere is joined; the cleaner is idempotent; a hyphen at the end of one parser item (page boundary) is handled explicitly and documented.
- Re-run the DEV benchmarks after the change, before freezing any config, because the cleaner is part of every supachunk arm.

## A2. FinanceBench loader and metric facts

- **Keys.** Evidence entries use `doc_name`, `evidence_page_num`, `evidence_text` and `evidence_text_full_page`. The public README says `evidence_doc_name`; the data does not. The question id is the string `financebench_id`.
- **Page indexing.** Page numbers are zero-indexed. Verified: for 189 of 189 evidence items, the PDF page whose extracted text best matches the dataset's own `evidence_text_full_page` equals `evidence_page_num`.
- **Shape.** 150 questions (50 each: metrics-generated, domain-relevant, novel-generated); 115 with one evidence item, 31 with two, 4 with three (189 items); 84 distinct PDFs, 165.5 MB of the repo's 674 MB (368 PDFs). Fetch only the referenced PDFs (`scripts/fetch_financebench.py`).
- **Strict containment is not usable as the primary metric.** Plain extraction reproduces the gold `evidence_text` strictly for 65.1% of items (PyMuPDF) and 53.4% (pypdf). Soft coverage of at least 0.8 within the evidence page is 97.4% and 96.3%. Make M2 (soft coverage within a single passage, threshold 0.8) the FinanceBench containment metric and report M1 beside it.
- **Evidence is long.** Median 216 alphanumeric tokens (BPE tokens will be higher), 25.9% over 300, median digit ratio 0.43. Most evidence is a whole table page. Budgets of 120 and 240 tokens cannot satisfy M2 within one passage, so **evaluate FinanceBench at budgets {800, 1600, 3200} only**, and compute C2 (the budget curve) on the prose corpora only. Update spec sections 1.1 (C2) and 8 (E2).
- **Five evidence items fall below 0.8** (financebench_id_04660, _10130 (two items), _02981, _05915): tables that continue onto the next page. Keep them. They are legitimate cross-page evidence.
- **Multi-evidence questions.** Score M2 per evidence item. Report a query-level strict rule (all items covered) and a lenient rule (any item covered).
- **Judge numeric rule.** For answer accuracy, accept numerically equal values after rounding to the gold answer's stated precision, or within 1% relative.

## A3. tiktoken needs the network on first use

`tiktoken.get_encoding("cl100k_base")` downloads its BPE file from `openaipublic.blob.core.windows.net`. That host was unreachable in the prep sandbox, so every strata tag computed there uses a 4-characters-per-token proxy (recorded in `prose_prep_report.json` as `strata_tokenizer`). In task T0, pre-fetch the encoding into `TIKTOKEN_CACHE_DIR`, commit the cache path to the README, and make CI use it so harness tests stay offline. In T3, recompute every `straddle` tag with real tokens.

## A4. Prose corpora: pinned, normalized, candidates generated

| | Kubernetes concepts docs | Rust Book |
|---|---|---|
| Source | `kubernetes/website` @ `8a1d8004bb13`, `content/en/docs/concepts` | `rust-lang/book` @ `c976903459e3`, `src/` |
| License | CC BY 4.0 (root LICENSE) | MIT or Apache-2.0 |
| Markdown files / docs kept | 189 / 180 | 112 / 101 |
| Words after normalization | 266,521 | 161,237 |
| Candidate evidence sentences | 5,634 (single 4,867; straddle 692; distractor 75) | 4,078 (single 3,426; straddle 450; distractor 202) |
| Picked for drafting (cap 3 per doc) | 220 across 114 docs | 219 across 84 docs |

Normalizer notes (`scripts/prep_prose.py`): Kubernetes pages use Hugo front matter and shortcodes (`glossary_tooltip`, `note`, `feature-state`, `code_sample`, `tabs`; 600+ `note` uses) which are stripped or flattened. The Rust Book uses mdBook includes (`{{#rustdoc_include}}`), `<Listing>` tags and HTML comments. Fenced code is dropped from both because evidence is prose. Use only `src/` for the Rust Book; the repo also holds `first-edition`, `second-edition`, `2018-edition` and `nostarch` copies.

Candidate rules: 10 to 45 words, no leading anaphora ("This", "It", "However"), no deictic phrases ("above", "following"), no table or markup residue, every 8-gram unique in the corpus, and at least one specific marker (digit, inline code, CamelCase, hyphenated term). `distractor` means another sentence shares a masked 6-gram but differs in its numbers; the likely other values are in `distractor_value_hints`. The 4-characters-per-token proxy decides `straddle` until A3 is done.

Distractor candidates are scarce in the Kubernetes corpus (75 total). If review leaves fewer than 20, extend with synthetic planted distractors, but keep them in a separate stratum label.

## A5. PDF test-set plan

- **Public set:** FinanceBench open sample (A2). Single-column SEC filings with running headers and page numbers; few soft hyphens; 319 of 12,013 pages (2.7%) look two-column by a block-position heuristic, so it is not a layout stress test.
- **Page-break straddles are plentiful.** 1,229 candidate pages ending mid-sentence across 63 of the 84 referenced filings (heaviest: PepsiCo 2021 and 2022 plan exhibits with 149 and 119; Walmart 2018 with 64; CVS 2022 with 49; Lockheed Martin 2022 with 40). `pdf_straddle_candidates.py` assembled 111 candidate passages from 48 filings, at most 3 per filing, skipping table-like and exhibit-boilerplate text.
- **Do not reuse the referenced filings for the in-house set.** The repo has 284 further PDFs with no gold. Re-run `pdf_straddle_candidates.py` and `rank_pdfs.py --local` on those instead, so the in-house and public sets share no documents. If you do reuse them, the document-clustered bootstrap (spec section 6) already handles the dependence, but say so in the report.
- **Two-column and soft-hyphen stress:** `data/acl_pdf_candidates.json` lists 24 ACL-sponsored papers (2021 ACL long, EMNLP main, NAACL main; 9 to 14 pages; the three DEV papers excluded), all CC BY 4.0. `rank_pdfs.py` downloads them and ranks by usable page-break sentences, soft hyphens and two-column share. The 2022 and 2023 volumes had no page metadata in the XML, so they were not sampled. NIST special publications (public domain) are a good additional source but their URLs are unverified; add them to a manifest and let `rank_pdfs.py` skip any that fail.
- **Third-party Anthology material** (COLING, LREC and similar) keeps its original copyright. Keep to ACL, EMNLP and NAACL volumes.

## A6. Vendor APIs: verified at these versions

Imports and signatures were checked by installing the packages (`manifests/corpora.json` lists them). The full `docling` converter was not installed, so the Docling parse path and its model downloads are unverified.

- LlamaIndex `SentenceWindowNodeParser.from_defaults(window_size=3, window_metadata_key="window", original_text_metadata_key="original_text", ...)` with `MetadataReplacementPostProcessor(target_metadata_key)`.
- LlamaIndex `HierarchicalNodeParser.from_defaults(chunk_sizes=None, chunk_overlap=20, ...)` with `get_leaf_nodes`. `AutoMergingRetriever(vector_retriever: VectorIndexRetriever, storage_context, simple_ratio_thresh=0.5, ...)` needs a `VectorIndexRetriever` over the leaf nodes and a `StorageContext` whose docstore holds the **whole node hierarchy**. The cached embedder must be wrapped as a LlamaIndex `BaseEmbedding`.
- LangChain 1.x: `ParentDocumentRetriever` lives in `langchain_classic.retrievers` (version 1.1.0). It takes `vectorstore`, `docstore`, `child_splitter`, `parent_splitter`, `search_kwargs`. Use `InMemoryVectorStore` and an in-memory docstore.
- Docling: `docling_core.transforms.chunker.hybrid_chunker.HybridChunker` (docling-core 2.110.0) has `tokenizer`, `merge_peers`, `repeat_table_header`, `omit_header_on_overflow`, `always_emit_headings`, and methods `chunk`, `contextualize`, `serialize`. `max_tokens` is carried by the tokenizer object, not a top-level field. It consumes a `DoclingDocument`, so the arm needs the full `docling` package for parsing.

## A7. Task-list changes

- **T0:** pre-fetch the tiktoken encoding (A3); pin the versions in `manifests/corpora.json`.
- **T2:** the FinanceBench loader uses the real key names (A2) and `fetch_financebench.py`.
- **T2b (new, blocks T5):** the hyphenation resolver in `supachunk` (A1) with its fixtures.
- **T3:** consume `data/gold_candidates_*.jsonl` as input to `gold_draft.py`; recompute strata with real tokens (A3).
- **T4:** implement soft coverage (M2) as the FinanceBench primary, and per-evidence-item scoring (A2).
- **T8 and the E2 definition:** FinanceBench budgets {800, 1600, 3200}; C2 on prose only.
