"""Chunk-size sensitivity: where does span-aware assembly matter most?

Re-ingests the corpus at small/large chunk sizes into separate collections and
measures containment for the designed-win categories. The expected honest
shape: supachunk's advantage is largest at small chunk sizes (more cuts to
heal) and shrinks as chunks grow — if the advantage inverts anywhere, that is
a finding.
"""

from __future__ import annotations

from typing import Any

import pytest
from corpus import BenchQuery
from flows import BaselineFlow, SupachunkFlow, contains_answer, ensure_vector_index, vector_search
from recording import BUDGET_TOKENS, TOP_K, _encoder, record

pytestmark = pytest.mark.benchmark

CHUNK_SIZES = (10, 36)  # words; the default (18) is covered by the main suite


@pytest.fixture(scope="module", params=CHUNK_SIZES)
def sized_flows(
    request: pytest.FixtureRequest, db: Any, embedder: Any, corpus: Any
) -> dict[str, Any]:
    size: int = request.param
    docs, queries = corpus
    encode_docs = _encoder(embedder, "document")

    baseline = BaselineFlow(db, chunk_words=size, suffix=f"_{size}")
    supa = SupachunkFlow(db, chunk_words=size, suffix=f"_{size}")
    baseline.ingest(docs, encode_docs)
    supa.ingest(docs, encode_docs)

    dimensions = len(encode_docs(["probe"])[0])
    ensure_vector_index(baseline.coll, dimensions)
    ensure_vector_index(supa.coll, dimensions)
    return {"size": size, "baseline": baseline, "supachunk": supa, "queries": queries}


def test_containment_across_chunk_sizes(
    sized_flows: dict[str, Any], ingested: dict[str, Any]
) -> None:
    size = sized_flows["size"]
    queries: list[BenchQuery] = [
        q for q in sized_flows["queries"] if q.category in ("midsentence", "bridge")
    ]
    rates = {}
    for name in ("baseline", "supachunk"):
        flow = sized_flows[name]
        contained = 0
        for query in queries:
            hits = vector_search(flow.coll, ingested["query_vectors"][query.text], TOP_K)
            context = flow.assemble(hits, BUDGET_TOKENS)
            contained += contains_answer(context, query)
        rates[name] = contained / len(queries)
    record(
        f"chunk-size sweep @{size} words (designed categories)",
        f"baseline {rates['baseline']:.0%}  supachunk {rates['supachunk']:.0%}",
    )
    assert rates["supachunk"] >= rates["baseline"], (size, rates)
