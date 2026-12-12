# H2H gate — status (handoff record)

Updated: 2026-12-12 10:15 PT (r1.1 review fixes applied). Branch: `h2h-gate`
(all work pushed; CI green including the `h2h-harness` job). Read `SPEC.md`
(now with the **Amendments r1.1** section) + `prep/SPEC_ADDENDUM.md` for the
contract; this file records exactly where execution stands.

## r1.1 pre-freeze review — fix status

| Review item | Status |
|---|---|
| 1. Prose straddle over-weighting | **Fixed**: C1/C2 prose containment is post-stratified to natural prevalence (straddle 0.098, from the full candidate pools); straddle stratum always reported separately; recorded in SPEC Amendments + protocol.yaml. |
| 2. Guard doesn't pin code; cmd_test stub | **Fixed**: guard now requires tag==HEAD + clean tree, records the sha, and a completion tag `h2h-ran-<rev>` survives results-dir deletion. `cmd_test` is fully wired (corpora groups incl. FinanceBench budgets per A2, frozen configs, run_flows, doc-clustered bootstrap + McNemar + Holm per competitor, post-stratification) and **dry-run on DEV end-to-end** (`run.py test --dev`). |
| 3. No RESERVE gold | **Done**: 155 reserve drafts (35+35 prose, 85 PDF singles; `split=reserve`), fully disjoint from TEST by evidence text and id, in `gold/reserve-*.draft.jsonl`. Sealed together with TEST gold at P3; reviewed only if revision r2 happens. |
| 4. Judge setup | **Fixed**: judge default `claude-sonnet-5-5` (newer + stronger than the generator, and cheaper than 4.6); unparseable judge replies retried once then scored incorrect with `judged_by="unparseable"` so the rate is reportable. Cross-vendor audit judge wired: gpt-5.4-mini-2026-03-17 (pinned, live-verified) re-judges the audit sample; agreement + kappa reported. |
| 5. Unequal tuning effort | **Fixed**: `tune.search_plan` — identical procedure (defaults-anchored one-factor sweep + seeded fill) and identical 24-evaluation budget for every arm. Claims evaluate arm `sc` only (SPEC amendment 2). |
| Wording: inferior case | **Fixed** in `claim_wording` (CI entirely below the margin). |
| MDE ignores clustering | **Fixed**: design-effect parameters (cluster size, ICC); C3 straddle underpower expectation recorded in SPEC amendment 6. |
| INCONCLUSIVE not in spec | **Fixed**: SPEC amendment 3 defines it. |
| Distractor substring match | **Fixed**: word-bounded ('30' no longer matches '300'). |
| Page attribution rewards width | **Fixed**: M7 now also returns total pages across scored passages. |
| Non-adjacent retrieval joins | **Fixed**: contiguous-group rule (span gap ≤8 chars / consecutive seqs). |
| Judge JSON crash | **Fixed** (see item 4). |
| E6 native identity for sc | **Fixed**: supachunk's native identity is normalized content + occurrence ordinal (the M6 measurement), not span position; edit positions aligned between item and raw-text views. |
| Key rotation | **Done**; new key verified and drafting resumed 2026-12-12. |

Open from the review: none — the cross-vendor audit judge landed with the
owner's OpenAI key (2026-12-12). The "expect C1 to fail / C2 maybe / GO-NARROW at best"
forecast stands — fairness items 1 and 5 above are what make that outcome
meaningful either way.

## r1.2 second review round — fix status (all closed 2026-12-12)

| Review item | Status |
|---|---|
| 1. Verdict not wired (blocking) | **Fixed**: `h2h/claims.py` assembles ClaimInputs (C1 weighted containment + token ratio, C2 weighted curve areas vs best/median, C3 PDF overall + straddle, C4 paired attribution + N/A check, C5 from judge results, domination at both budgets); `cmd_test` runs records -> claims -> verdict -> `REPORT_<rev>.md` in one pass; exercised on DEV (`test --dev`) and on synthetic fixtures covering evaluated claims and all verdicts. |
| 2. Estimand not in inference | **Fixed**: `weighted_paired_bootstrap` (doc-clustered, per-query stratum weights, bootstrap p, Holm across competitors) carries the post-stratified estimand through C1/C2/domination; caveat recorded that natural prevalence = prevalence among prep-filtered candidates. |
| 3. TEST inputs unpinned | **Fixed**: `run.py freeze-inputs` hashes every gitignored input (normalized prose, page texts, 22 selected PDFs, FinanceBench questions + exactly the 84 referenced filings) into committed `configs/inputs_manifest.json`; the guard verifies hashes and refuses unfrozen extras. Run it at P3 and commit before tagging. |
| 4. Public-index contamination | **Fixed**: `load_pdf_corpus(doc_ids=...)` restricts test-pdf-public to the 84 referenced filings (the directory also holds the 50 in-house source docs). |
| 5. Coverage visibility | **Fixed**: `tune_arm` reports best-so-far trajectory, grid size, coverage, and a `still_rising` flag per arm. |
| 6. RESERVE straddles | **Fixed**: 36 cross-page straddle reserve drafts (disjoint ids) via the new `cross_page_candidates` extractor — C3 is retestable at r2. |
| 7. Cross-vendor rule | **Fixed** (amendment 14): C5 cannot hold unless human kappa >= 0.7 AND cross-vendor kappa >= 0.7; gate state is named in the claim wording. |

## Phase map

| Phase | State |
|---|---|
| P0 build (T0–T13) | **Done.** 258 tests green; mypy `--strict` clean; CI job green. Exceptions: the E4 reranker and E7 scale/latency runners are not yet built (descriptive experiments, non-blocking for the verdict). |
| P1 DEV exploration | Open (dry-run machinery proven; see below). |
| P2 tune | Ready, not run (grids declared, ≤24-config sampler tested). |
| P3 freeze + seal | **Blocked on Jeff's gold review.** |
| P4 sealed TEST run | Guarded (`run.py test` refuses untagged/unsealed/re-runs; tested). |
| E5 accuracy gate | Pipeline built; spend needs Jeff's `plan` sign-off. |

## The critical path: gold review (Jeff, ~511 items)

From `benchmarks/h2h/`, resumable in any number of sittings — decisions
persist in `*.decisions.jsonl` next to each draft file:

```bash
python -m h2h.gold_review gold/test-prose-a.draft.jsonl    gold/test-prose-a.jsonl     # 213 (k8s)
python -m h2h.gold_review gold/test-prose-b.draft.jsonl    gold/test-prose-b.jsonl     # 218 (Rust Book)
python -m h2h.gold_review gold/test-pdf-inhouse.draft.jsonl gold/test-pdf-inhouse.jsonl # 80 (37 straddles)
```

- Drafted by `claude-haiku-5-5` (~570 calls, cached in
  `results/llm_cache.sqlite`); every draft passes the validators (verbatim
  folded evidence / page-anchored for PDFs, 6-gram leakage, ≤25-word
  answers); rejects with reasons sit beside each draft file.
- `test-pdf-public` = FinanceBench's own 150 questions: external gold,
  mapped by `h2h.corpora.financebench.to_gold` at run time, no review.
- After review: `python -c "from h2h.gold import seal_gold; from pathlib import Path; seal_gold(Path('gold'))"`
  — gold is immutable from then on.

## Then, in order

1. **P2 tuning** (no LLM spend; embeddings cached): per-arm grids from
   `configs/arms/*.yaml` on DEV (dev-fastapi n=55, dev-starlette n=26,
   dev-pdf n=18) via `h2h/tune.py`; winner per arm →
   `configs/frozen_configs.json` (sha-stamped). Watch: untuned defaults put
   the sc family at 256-token chunks (tight-budget collapse) and lc-parent
   at 2000-token parents (empty contexts) — both have in-grid remedies
   (`chunk_tokens`, `truncate` packer, `parent_tokens: 1024`).
2. **P3 freeze**: commit `protocol.yaml` + frozen configs + `gold/SEALED.json`
   + lockfile; tag `h2h-prereg-r1`. Jeff reviews `docs/arm_fidelity.md`
   deviations before the tag (SPEC 12.3).
3. **Docling pre-parse batch** (operational, start early — it is hours of
   CPU): the 22 in-house PDFs include `PEPSICO_2016_10K` at **527 pages**;
   `sc` and `docling-hybrid` need `DoclingDocument` parses at run time.
   Caches: `<pdf>.parsed.pkl` (M6 loader) and `<pdf>.dldoc.json`
   (docling-hybrid arm), written next to the PDFs under `benchmarks/data/`.
4. **P4**: `python benchmarks/h2h/h2h/run.py test --revision r1` (the guard
   enforces tag/seal/one-run). The E1/E2 orchestration calls
   `h2h.experiments.run_flows` per corpus set; wiring the corpora/claims
   into `cmd_test` is the one remaining assembly step (~an hour of work,
   deliberately left until the sealed inputs exist).
5. **E5**: `plan` prints exact new-call counts from the cache before any
   spend (rough ceiling ~13k calls: 9 arms × budgets × ~650 test queries);
   generator `claude-haiku-5-5`, judge `claude-sonnet-4-6`
   (`H2H_GENERATOR_MODEL`/`H2H_JUDGE_MODEL`); caps `H2H_MAX_LLM_CALLS`,
   `H2H_MAX_LLM_USD` (+ `H2H_USD_PER_MTOK_IN/_OUT`). Then 100-pair blind
   audit → Cohen's kappa ≥ 0.7 or judge-prompt revision on DEV.
6. **Report**: `report.py` computes claims C1–C5 and the verdict
   mechanically; prose may not exceed the generated wording.

## Environment / operational facts

- **API key**: `~/.config/supachunk-h2h.env` (`ANTHROPIC_API_KEY=...`,
  chmod 600); load with `set -a && source ~/.config/supachunk-h2h.env && set +a`.
  The key was once echoed into a session log — **rotation recommended**.
- **Caches** (all under `benchmarks/h2h/results/`, gitignored):
  `llm_cache.sqlite` (draft completions — re-drafting is free),
  `embed_cache.sqlite` (voyage-4-nano vectors), `env.json`, `dev_dryrun/`.
- **Data** (`benchmarks/data/`, gitignored, regenerable):
  - `financebench/` — pinned checkout; 84 referenced + 50 unreferenced PDFs
    (sparse); re-fetch via `prep/scripts/fetch_financebench.py`, expand via
    `git sparse-checkout add`.
  - `src-repos/{k8s-website,rust-book}` — pinned sparse checkouts
    (manifest: `prep/manifests/corpora.json`).
  - `prose_prep/` — normalized corpora + candidates
    (`prep/scripts/prep_prose.py K8S RUST OUT`, real tiktoken via
    `TIKTOKEN_CACHE_DIR=.tiktoken_cache`).
  - `pdf_inhouse/` — ACL downloads + rankings (`prep/scripts/rank_pdfs.py`),
    selected set symlinks, `out/page_texts.jsonl` (drafting validation),
    merged candidate pool.
- **Dev corpora for tuning**: dev-fastapi/dev-starlette/dev-pdf live in
  `benchmarks/data/{real,holdout,pdf}` (M6 downloads). The Starlette set
  joined DEV per the SPEC (it was spent as a holdout in M6.1).

## Library changes on this branch (shipping in 0.2)

- **Conservative dehyphenation** (T2b, addendum A1): document-vocabulary
  attestation; `dehyphenate_line_breaks` deprecated; DEV benchmarks re-run
  with no regression; canonical hashes change for hyphen-bearing docs.
- **stitch() marker-cost budget fix**: discontinuity markers are now inside
  the budget (exact-counter 801/800 overrun caught by T5).
- `scoring.fold` extended twice, both verdict-neutral re-runs recorded:
  markdown inline markup (backticks/asterisks; docling-hybrid 45→76 was
  serialization artifact) — the M6 suite verdicts are unchanged.

## Standing findings to carry into the report

- Dev table (untuned, M6-comparable 32-token chunks where applicable):
  naive 73/73, li-window 89/58, li-automerge **93**/55, lc-parent 22/0,
  neighbor 87/80, sc 84/80, sc+expand 85/80, sc-sent 84/84,
  docling-hybrid 76/55 (@800/@240). li-automerge is the one to beat.
  lc-parent/docling-hybrid lows were audited (SPEC rule 4): budget
  interaction and serialization artifacts, not wiring bugs.
- ACL vs SEC hyphen profiles bracket the dehyphenation problem:
  ~75% hard (filings) vs massively soft (LaTeX papers).
- 4 straddle candidates were unreconstructable because the page break
  splits a hyphenated word — a word-boundary-split limitation, recorded.

## Supersession note

This gate subsumes the earlier spec.md M6.2 "next increment" (Docling
HybridChunker baseline → the `docling-hybrid` arm; ≥50 PDF queries with
≥10 straddles → the in-house set at 80/37; the pre-registered straddle
success rule → claim C3's straddle-superiority test under Holm).
