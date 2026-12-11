"""Run-to-run variance: the headline comparison across three corpus seeds.

Each seed is a genuinely different corpus (different products, values and
filler from the same generator). 50 queries per seed means each query is 2
percentage points; the spread across seeds bounds how seriously any single
run's number should be taken.
"""

from __future__ import annotations

from typing import Any

import pytest
from corpus import build_corpus
from flows import BaselineFlow, SupachunkFlow, contains_answer, ensure_vector_index, vector_search

from conftest import BUDGET_TOKENS, NUM_DOCS, TOP_K, _encoder, record

pytestmark = pytest.mark.benchmark

EXTRA_SEEDS = (8, 9)  # seed 7 is the main suite's corpus


def _containment(flow: Any, queries: list, query_vectors: dict[str, list[float]]) -> float:
    contained = 0
    for query in queries:
        hits = vector_search(flow.coll, query_vectors[query.text], TOP_K)
        contained += contains_answer(flow.assemble(hits, BUDGET_TOKENS), query)
    return contained / len(queries)


def test_headline_gap_holds_across_seeds(
    db: Any, embedder: Any, ingested: dict[str, Any], retrievals: dict[str, Any]
) -> None:
    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")

    # Seed 7 numbers from the main suite's cached retrievals.
    results: dict[int, dict[str, float]] = {
        7: {
            name: sum(
                contains_answer(ingested[name].assemble(retrievals[name][q.text], BUDGET_TOKENS), q)
                for q in ingested["queries"]
            )
            / len(ingested["queries"])
            for name in ("baseline", "supachunk")
        }
    }

    for seed in EXTRA_SEEDS:
        docs, queries = build_corpus(num_docs=NUM_DOCS, seed=seed)
        baseline = BaselineFlow(db, suffix=f"_s{seed}")
        supa = SupachunkFlow(db, suffix=f"_s{seed}")
        baseline.ingest(docs, encode_docs)
        supa.ingest(docs, encode_docs)
        dimensions = len(encode_docs(["probe"])[0])
        ensure_vector_index(baseline.coll, dimensions)
        ensure_vector_index(supa.coll, dimensions)
        vectors = encode_query([q.text for q in queries])
        query_vectors = {q.text: v for q, v in zip(queries, vectors, strict=True)}
        results[seed] = {
            "baseline": _containment(baseline, queries, query_vectors),
            "supachunk": _containment(supa, queries, query_vectors),
        }

    gaps = [results[s]["supachunk"] - results[s]["baseline"] for s in results]
    for seed, r in sorted(results.items()):
        record(
            f"variance seed {seed} (overall containment)",
            f"baseline {r['baseline']:.0%}  supachunk {r['supachunk']:.0%}  "
            f"gap {r['supachunk'] - r['baseline']:+.0%}",
        )
    record(
        "variance gap across seeds",
        f"min {min(gaps):+.0%}  mean {sum(gaps) / len(gaps):+.0%}  max {max(gaps):+.0%}",
    )
    # The direction must hold on every seed, not just the tuned one.
    assert min(gaps) > 0, results
