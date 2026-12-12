# H2H benchmark harness

Head-to-head gate: supachunk vs. real, vendor-maintained RAG assembly
pipelines. The contract is [SPEC.md](./SPEC.md) (gate spec r1) plus
[prep/SPEC_ADDENDUM.md](./prep/SPEC_ADDENDUM.md) (findings A1–A7 from data
prep, including the conservative-dehyphenation fix that landed as T2b).
`prep/` is the verbatim prep-bundle: pinned corpus manifests, re-runnable
audit/candidate scripts and their outputs (gold *candidates* only — no gold
questions exist yet; authoring is T3 with human review).

## Layout

```
SPEC.md  prep/              # the contract and the prep bundle
configs/protocol.yaml       # budgets, margin, alpha, seeds, tokenizer (frozen at P3)
configs/arms/<arm>.yaml     # per-arm tuning grids (≤ 24 configs; T5/T6)
docs/arm_fidelity.md        # vendor-usage fidelity + every deviation (review before P3)
h2h/                        # the harness package (arm-agnostic core + arms/)
gold/                       # gold sets + SEALED.json hashes (T3; immutable after seal)
tests/                      # harness unit tests: no network, no models, no Docker
results/                    # env.json, tune/, test_r1/ (immutable after the run)
```

## Setup

Python ≥ 3.11. From the repo root:

```bash
pip install --group h2h            # exact pins; lockfile: requirements.lock
python benchmarks/h2h/h2h/run.py prefetch-tiktoken   # one-time, needs network
python benchmarks/h2h/h2h/run.py env                 # writes results/env.json, verifies pins
```

The tiktoken `cl100k_base` encoding caches into `benchmarks/h2h/.tiktoken_cache`
(gitignored). Harness tests and offline runs set `TIKTOKEN_CACHE_DIR` to that
path; CI must restore or prefetch it (T12).

## Checks

```bash
pytest benchmarks/h2h/tests -q                 # harness unit tests (offline)
ruff check benchmarks/h2h && ruff format --check benchmarks/h2h
mypy --strict --python-version 3.12 benchmarks/h2h/h2h   # harness needs 3.11+ (tomllib)
```

CI runs exactly these (the `h2h-harness` job): no network in tests, no model
downloads, no Docker. Heavyweight runs are manual:

```bash
# All nine arms end to end on dev-fastapi (needs the local embedding model):
H2H_DEV_ARMS=1 pytest benchmarks/h2h/tests/test_arms_dev_corpus.py -q -s
# T13 small-n dry run through the full runner + the E5 call plan:
python benchmarks/h2h/h2h/run.py dev-dry-run --docs 8 --queries 10
# FinanceBench evidence-reproducibility audit (needs the fetched corpus):
python benchmarks/h2h/h2h/run.py financebench-dryrun benchmarks/data/financebench
# Sealed TEST phase (refuses to run unless tagged, sealed and fresh):
python benchmarks/h2h/h2h/run.py test --revision r1
```

## Gold authoring (T3)

```bash
# 1. LLM drafts questions from the prep candidates (needs ANTHROPIC_API_KEY):
H2H_MAX_LLM_CALLS=300 python -m h2h.gold_draft \
    prep/data/gold_candidates_test-prose-a.jsonl gold/test-prose-a.draft.jsonl \
    --corpus-root /path/to/normalized/corpus
# 2. Jeff reviews every item (resumable; decisions persist in *.decisions.jsonl):
python -m h2h.gold_review gold/test-prose-a.draft.jsonl gold/test-prose-a.jsonl
# 3. Seal (gold files are immutable afterwards; run.py test verifies hashes):
python -c "from h2h.gold import seal_gold; from pathlib import Path; seal_gold(Path('gold'))"
```

LLM calls go through an exact-prompt SQLite cache (`results/llm_cache.sqlite`)
and abort past `H2H_MAX_LLM_CALLS`. Drafting model: `H2H_DRAFT_MODEL`
(default `claude-haiku-5-5`; provider Anthropic — lightweight models by
decision 2026-12-11). Evidence text is never written by the LLM: it stays the
prep candidate's verbatim span, and drafts failing the validators (verbatim
evidence, 6-gram query/evidence leakage, 25-word answers) are auto-rejected
with reasons. Strata are recomputed with real cl100k_base token counts (A3).

## Integrity rules (short form — SPEC section 12 governs)

- No arm-specific code outside the `Arm` interface; metrics/packer/stats stay
  arm-agnostic.
- TEST gold and TEST results stay unopened until P4; hashes are checked, not read.
- Every deviation from vendor docs goes in `docs/arm_fidelity.md` before the freeze.
- No metric or scorer changes after DEV exploration without a written rationale
  recorded before TEST.
- Every reported number comes from `report.py`.
