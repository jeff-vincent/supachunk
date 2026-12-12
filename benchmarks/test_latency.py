"""Latency: stitch() assembly overhead vs naive joining, and end-to-end query time."""

from __future__ import annotations

import time
from statistics import mean
from typing import Any

import pytest
from flows import vector_search
from recording import record

pytestmark = pytest.mark.benchmark

REPEATS = 5


def _assembly_times(ingested: dict[str, Any], flow_name: str) -> list[float]:
    flow = ingested[flow_name]
    times: list[float] = []
    for query in ingested["queries"]:
        hits = vector_search(flow.coll, ingested["query_vectors"][query.text], ingested["k"])
        for _ in range(REPEATS):
            started = time.perf_counter()
            flow.assemble(hits, ingested["budget"])
            times.append(time.perf_counter() - started)
    return times


def test_assembly_overhead_is_negligible(ingested: dict[str, Any]) -> None:
    base = _assembly_times(ingested, "baseline")
    supa = _assembly_times(ingested, "supachunk")
    record(
        "assembly latency (mean)",
        f"baseline {mean(base) * 1000:.2f}ms  supachunk {mean(supa) * 1000:.2f}ms",
    )
    # The whole value proposition assumes stitching is cheap: resolve + span
    # arithmetic must stay well under typical embedding/LLM latencies.
    assert mean(supa) < 0.050, f"stitch assembly too slow: {mean(supa) * 1000:.1f}ms"


def test_end_to_end_query_latency(ingested: dict[str, Any]) -> None:
    results = {}
    for name in ingested["flow_names"]:
        flow = ingested[name]
        times = []
        for query in ingested["queries"]:
            started = time.perf_counter()
            flow.query(ingested["query_vectors"][query.text], ingested["k"], ingested["budget"])
            times.append(time.perf_counter() - started)
        results[name] = mean(times)
    record(
        "end-to-end query latency (mean)",
        "  ".join(f"{name} {value * 1000:.1f}ms" for name, value in results.items()),
    )
    # Stitching adds one cached document fetch; it must not blow up query
    # time, and should stay comparable to the neighbor flow's extra lookups.
    assert results["supachunk"] < results["baseline"] * 3 + 0.05
