"""T5 acceptance on dev-fastapi (SPEC T5): heavyweight, env-gated.

Run explicitly::

    H2H_DEV_ARMS=1 pytest benchmarks/h2h/tests/test_arms_dev_corpus.py -s

Needs the M6 real corpus (benchmarks/download_real_corpus.py) and the local
embedding model. Asserts: no budget overflow anywhere, and sc containment at
or above naive at the primary budget. Prints the per-arm table so deviations
from the M6 README numbers can be explained (different chunker: shared
token splitter here vs 18-word semchunk there; exact index vs Atlas kNN).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from h2h.arms import TEXT_ARMS, make_arm
from h2h.corpora import PreparedCorpusData, PreparedDoc, bench_module
from h2h.embed import CachedEmbedder, sentence_transformer_encode
from h2h.gold import Evidence, GoldItem
from h2h.metrics import score_query
from h2h.packing import enforce_budget

REAL_DATA = Path(__file__).resolve().parents[2] / "data" / "real"
MODEL_ID = "MongoDB/voyage-4-nano"
PRIMARY_BUDGET = 800
TIGHT_BUDGET = 240

pytestmark = pytest.mark.skipif(
    not os.environ.get("H2H_DEV_ARMS"),
    reason="heavyweight dev-corpus run: set H2H_DEV_ARMS=1 (needs model + corpus)",
)

# M6-comparable operating point: the M6 flows chunked at 18 words (~25
# tokens); 32 tokens is the nearest splitter size. The untuned 256-token grid
# default is a different regime (big chunks favor raw coverage; whole-passage
# budgeting wastes) — picking operating points is P2 tuning's job, not this
# acceptance check's.
ACCEPTANCE_PARAMS = {"chunk_tokens": 32, "k": 5}


@pytest.fixture(scope="module")
def dev_corpus() -> tuple[PreparedCorpusData, list[GoldItem]]:
    if not REAL_DATA.exists():
        pytest.skip("run benchmarks/download_real_corpus.py first")
    real = bench_module("real_corpus")
    bench_docs, bench_queries = real.load_real_corpus()
    docs = tuple(
        PreparedDoc(
            doc_id=d.doc_id,
            raw_text="\n".join(d.raw_pages),
            items=tuple(d.items),
            raw_pages=tuple(d.raw_pages),
            source_path=REAL_DATA / f"{d.doc_id}.md",  # lets docling-hybrid parse it
        )
        for d in bench_docs
    )
    items = [
        GoldItem(
            id=f"fastapi-{i}",
            corpus="dev-fastapi",
            doc_id=q.doc_id,
            query=q.text,
            answer="",
            evidence=[Evidence(doc_id=q.doc_id, text=p) for p in q.required_phrases],
            split="dev",
            reviewed=True,
        )
        for i, q in enumerate(bench_queries)
    ]
    return PreparedCorpusData("dev-fastapi", docs), items


@pytest.fixture(scope="module")
def embedder(tmp_path_factory: pytest.TempPathFactory) -> CachedEmbedder:
    cache = tmp_path_factory.mktemp("embed") / "cache.sqlite"
    return CachedEmbedder(MODEL_ID, sentence_transformer_encode(MODEL_ID), cache_path=cache)


def test_dev_fastapi_acceptance(
    dev_corpus: tuple[PreparedCorpusData, list[GoldItem]], embedder: CachedEmbedder
) -> None:
    corpus, items = dev_corpus
    containment: dict[str, dict[int, float]] = {}
    tokens: dict[str, float] = {}
    arm_ids = [*TEXT_ARMS, "docling-hybrid"]  # every arm runs end to end (T6)
    for arm_id in arm_ids:
        arm = make_arm(arm_id)
        stats = arm.build(corpus, embedder, dict(ACCEPTANCE_PARAMS))
        assert stats.embedded_units > 0
        per_budget: dict[int, float] = {}
        for budget in (PRIMARY_BUDGET, TIGHT_BUDGET):
            hits = 0
            total_tokens = 0
            for item in items:
                result = arm.retrieve(item.query, budget)
                _, overflowed = enforce_budget(result.context, budget)
                assert not overflowed, (arm_id, budget, item.id)
                score = score_query(item, result)
                hits += int(score.strict)
                total_tokens += score.tokens
            per_budget[budget] = hits / len(items)
            if budget == PRIMARY_BUDGET:
                tokens[arm_id] = total_tokens / len(items)
        containment[arm_id] = per_budget

    print(f"\ndev-fastapi (n={len(items)})")
    for arm_id, per_budget in containment.items():
        print(
            f"  {arm_id:10s} @800 {per_budget[PRIMARY_BUDGET]:5.0%}  "
            f"@240 {per_budget[TIGHT_BUDGET]:5.0%}  mean tokens {tokens[arm_id]:4.0f}"
        )
    # Acceptance: sc at or above naive at the primary budget.
    assert containment["sc"][PRIMARY_BUDGET] >= containment["naive"][PRIMARY_BUDGET]
