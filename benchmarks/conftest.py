"""Benchmark fixtures: Dockerized MongoDB Atlas Local, the embedding model,
one-time corpus ingestion through both flows, and a results table printed in
the pytest terminal summary."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from typing import Any

import pytest
from corpus import build_corpus
from flows import (
    BaselineFlow,
    CleanedBaselineFlow,
    IngestStats,
    NeighborExpansionFlow,
    SentenceWindowFlow,
    SupachunkExpandFlow,
    SupachunkFlow,
    SupachunkSentenceFlow,
    ensure_vector_index,
)

MODEL_NAME = os.environ.get("SUPACHUNK_BENCH_MODEL", "MongoDB/voyage-4-nano")
NUM_DOCS = int(os.environ.get("SUPACHUNK_BENCH_DOCS", "10"))
TOP_K = int(os.environ.get("SUPACHUNK_BENCH_K", "5"))
BUDGET_TOKENS = int(os.environ.get("SUPACHUNK_BENCH_BUDGET", "800"))

RESULTS: dict[str, str] = {}


def record(metric: str, value: str) -> None:
    RESULTS[metric] = value


def pytest_terminal_summary(terminalreporter: Any) -> None:
    if not RESULTS:
        return
    terminalreporter.section("supachunk benchmark results")
    width = max(len(k) for k in RESULTS)
    for metric, value in RESULTS.items():
        terminalreporter.write_line(f"  {metric.ljust(width)}  {value}")


@pytest.fixture(scope="session")
def mongo_uri() -> Iterator[str]:
    if shutil.which("docker") is None:
        pytest.skip("docker is not available")
    run = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "-p",
            "127.0.0.1:0:27017",
            "mongodb/mongodb-atlas-local:latest",
        ],
        capture_output=True,
        text=True,
    )
    if run.returncode != 0:
        pytest.skip(f"could not start mongodb-atlas-local: {run.stderr.strip()}")
    container = run.stdout.strip()
    try:
        port_info = (
            subprocess.run(
                ["docker", "port", container, "27017/tcp"], capture_output=True, text=True
            )
            .stdout.strip()
            .splitlines()[0]
        )
        port = port_info.rsplit(":", 1)[1]
        uri = f"mongodb://127.0.0.1:{port}/?directConnection=true"

        from pymongo import MongoClient

        deadline = time.monotonic() + 180
        last_error = ""
        while time.monotonic() < deadline:
            try:
                MongoClient(uri, serverSelectionTimeoutMS=2000).admin.command("ping")
                break
            except Exception as exc:  # noqa: BLE001 - readiness probing
                last_error = str(exc)
                time.sleep(2.0)
        else:
            pytest.skip(f"mongodb-atlas-local never became ready: {last_error}")
        yield uri
    finally:
        subprocess.run(["docker", "rm", "-f", container], capture_output=True)


@pytest.fixture(scope="session")
def db(mongo_uri: str) -> Any:
    from pymongo import MongoClient

    return MongoClient(mongo_uri).get_database("bench")


@pytest.fixture(scope="session")
def embedder() -> Any:
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(MODEL_NAME, trust_remote_code=True)
    except Exception as exc:  # noqa: BLE001 - model download/load can fail offline
        pytest.skip(f"could not load embedding model {MODEL_NAME!r}: {exc}")
    record("embedding model", MODEL_NAME)
    return model


def _encoder(model: Any, kind: str) -> Any:
    prompts = getattr(model, "prompts", None) or {}
    prompt_name = kind if kind in prompts else None

    def encode(texts: Any) -> list[list[float]]:
        vectors = model.encode(
            list(texts),
            prompt_name=prompt_name,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vectors]

    return encode


@pytest.fixture(scope="session")
def corpus() -> Any:
    return build_corpus(num_docs=NUM_DOCS)


@pytest.fixture(scope="session")
def ingested(db: Any, embedder: Any, corpus: Any) -> dict[str, Any]:
    """Ingest the corpus through every flow once, build vector indexes."""
    docs, queries = corpus
    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")

    baseline = BaselineFlow(db)
    cleaned = CleanedBaselineFlow(db)
    sentence_window = SentenceWindowFlow(db)
    supa = SupachunkFlow(db)
    supa_sent = SupachunkSentenceFlow(db)
    neighbor = NeighborExpansionFlow(db)
    supa_expand = SupachunkExpandFlow(db)

    stats: dict[str, IngestStats] = {
        baseline.name: baseline.ingest(docs, encode_docs),
        cleaned.name: cleaned.ingest(docs, encode_docs),
        sentence_window.name: sentence_window.ingest(docs, encode_docs),
        supa.name: supa.ingest(docs, encode_docs),
        supa_sent.name: supa_sent.ingest(docs, encode_docs),
    }
    # The neighbor flow shares the naive baseline's chunks and index; the
    # expand flow shares supachunk's. Both differ only at assembly time.
    neighbor.coll = baseline.coll
    supa_expand.coll = supa.coll
    supa_expand.store = supa.store

    dimensions = len(encode_query(["probe"])[0])
    for flow in (baseline, cleaned, sentence_window, supa, supa_sent):
        ensure_vector_index(flow.coll, dimensions)

    for name, stat in stats.items():
        record(f"ingest ({name})", f"{stat.chunk_count} chunks in {stat.seconds:.2f}s")
    record("corpus", f"{len(docs)} docs, {len(queries)} queries, k={TOP_K}, budget={BUDGET_TOKENS}")

    vectors = encode_query([q.text for q in queries])
    query_vectors = {q.text: v for q, v in zip(queries, vectors, strict=True)}
    flows = {
        f.name: f
        for f in (baseline, cleaned, neighbor, sentence_window, supa, supa_sent, supa_expand)
    }
    return {
        **flows,
        "flow_names": list(flows),
        "docs": docs,
        "queries": queries,
        "query_vectors": query_vectors,
        "k": TOP_K,
        "budget": BUDGET_TOKENS,
    }


@pytest.fixture(scope="session")
def retrievals(ingested: dict[str, Any]) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Vector-search hits per flow per query, fetched once so sweeps and
    metrics re-assemble contexts without re-searching."""
    from flows import vector_search

    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for name in ingested["flow_names"]:
        flow = ingested[name]
        out[name] = {
            q.text: vector_search(flow.coll, ingested["query_vectors"][q.text], ingested["k"])
            for q in ingested["queries"]
        }
    return out
