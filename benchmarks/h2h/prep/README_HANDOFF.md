# H2H prep bundle: handoff

Prepared 2026-12-11 for the H2H Benchmark Gate Spec r1. Read `SPEC_ADDENDUM.md` first: it lists the findings that change the spec and one blocking bug in the supachunk cleaner.

## What is in the bundle

| Path | What it is | Regenerate with |
|---|---|---|
| `SPEC_ADDENDUM.md` | Findings and required spec or code changes (A1 to A7) | n/a |
| `manifests/corpora.json` | Pinned commits, licenses, verified vendor versions, imports and signatures | n/a |
| `scripts/fetch_financebench.py` | Fetches FinanceBench data and only the 84 referenced PDFs at the pinned commit | run once |
| `scripts/audit_financebench.py` | Page indexing, evidence reproducibility, hyphen, page-break and column scan | `python audit_financebench.py REPO OUT` |
| `scripts/label_hyphens.py` | Auto-labels end-of-line hyphens as soft, hard, ambiguous or unknown | `python label_hyphens.py REPO OUT` |
| `scripts/prep_prose.py` | Normalizes the Kubernetes and Rust docs; emits stratified gold candidates | `python prep_prose.py K8S_REPO RUST_REPO OUT` |
| `scripts/pdf_straddle_candidates.py` | Assembles sentences that cross a page break; emits gold candidates | `python pdf_straddle_candidates.py REPO OUT [cap] [total]` |
| `scripts/rank_pdfs.py` | Downloads candidate PDFs, scans them, ranks them for the PDF claims, selects the top N | `python rank_pdfs.py --manifest ... --dest ... --top 24` |
| `data/financebench_*` | Per-evidence audit (CSV), summary (JSON), 1,229 page-continuation candidates | audit script |
| `data/hyphen_label_counts.json`, `fixtures/hyphen_labeled_sample.json` | Hyphen label counts and a 240-item labeled sample (60 per label) for unit tests | label script |
| `data/gold_candidates_test-prose-a.jsonl`, `..._test-prose-b.jsonl` | 220 and 219 verbatim evidence sentences with context and strata | prose script |
| `data/gold_candidates_test-pdf-inhouse_straddle.jsonl` | 111 cross-page passages from 48 filings | straddle script |
| `data/acl_pdf_candidates.json` | 24 ACL-sponsored papers (CC BY 4.0), DEV papers excluded | enumerated from Anthology XML |
| `data/prose_prep_report.json` | Corpus and candidate counts, and the strata tokenizer used | prose script |

The normalized corpus text and the source repositories are not included. Both are reproducible from the pinned commits in `manifests/corpora.json`.

## Headline numbers

- **FinanceBench:** 150 questions, 189 evidence items, 84 PDFs. Evidence page numbers are zero-indexed (189 of 189 verified). Plain extraction reproduces the gold evidence strictly in 65.1% (PyMuPDF) or 53.4% (pypdf) of items, and with at least 80% token coverage in 97.4% or 96.3%. Median evidence is 216 alphanumeric tokens; 25.9% is over 300.
- **Across the 84 PDFs (12,013 pages):** 1,780 end-of-line hyphens, of which 74.7% are genuine hyphens and 1.3% are soft line-break artifacts. 1,229 page-spanning sentence candidates in 63 filings. 319 pages (2.7%) look two-column.
- **Prose candidates:** Kubernetes 5,634 and Rust 4,078 candidate sentences, with straddle and distractor strata (counts in the addendum).

## How to resume

1. Read `SPEC_ADDENDUM.md`, then the H2H spec. Apply A7 to the task list.
2. In the supachunk repo, implement the hyphenation resolver (A1, task T2b) using `fixtures/hyphen_labeled_sample.json`, and re-run the DEV benchmarks.
3. T0: scaffold `benchmarks/h2h/`, pin versions from `manifests/corpora.json`, pre-fetch the tiktoken encoding (A3).
4. T2: write loaders. Fetch FinanceBench with `scripts/fetch_financebench.py`.
5. Recompute strata with real tokens, then feed the candidate files to `gold_draft.py` (T3). Jeff reviews every test item in `gold_review.py`.
6. On a machine with internet access to aclanthology.org, run `rank_pdfs.py` on `data/acl_pdf_candidates.json`. Run `pdf_straddle_candidates.py` and `rank_pdfs.py --local` on the 284 unreferenced FinanceBench PDFs for the in-house straddle set (A5).

## Not done

- **No gold questions were written.** The spec's authoring protocol is an LLM draft plus full human review. The candidate files are the inputs; no query or answer text exists yet.
- **The ACL and NIST PDFs were not downloaded.** The prep sandbox reaches GitHub and PyPI but not aclanthology.org, nvlpubs.nist.gov or arxiv.org. The ACL candidate list is built from Anthology metadata only; nothing was scanned for layout. `rank_pdfs.py` was dry-run on two local PDFs and works.
- **Docling was not run.** The full `docling` package and its model downloads were not installed, and the Docling parse path is unverified. Only `docling-core`'s `HybridChunker` import and fields were checked.
- **No embeddings, no model, no vendor retriever was executed.** Import paths and signatures were verified; behavior was not.
- **Strata are approximate** until real token counts replace the 4-characters-per-token proxy (A3).
- **FinanceBench license** is unclear (no LICENSE file at the repo root; the dataset card is reported as CC BY-NC 4.0). Treat it as non-commercial and do not redistribute the PDFs.
- **Hyphen labels are silver.** They come from a document-vocabulary heuristic. A human spot-check of about 30 items is still needed.
