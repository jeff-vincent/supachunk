"""PDF-corpus benchmark: real PDFs parsed with Docling.

This is where the page-label, furniture-cleaning and cross-page claims meet
real input. Skips unless docling is installed and PDFs + gold evidence are
prepared (see pdf_corpus.py for setup).
"""

from __future__ import annotations

from typing import Any

import pytest
from flows import (
    BaselineFlow,
    SupachunkFlow,
    contains_answer,
    ensure_vector_index,
    vector_search,
)

from conftest import BUDGET_TOKENS, TOP_K, _encoder, record
from supachunk import build_canonical

pytestmark = pytest.mark.benchmark


@pytest.fixture(scope="module")
def pdf(db: Any, embedder: Any) -> dict[str, Any]:
    pytest.importorskip("docling", reason="pip install docling for the PDF corpus")
    from pdf_corpus import load_pdf_corpus

    try:
        docs, queries = load_pdf_corpus()
    except FileNotFoundError as exc:
        pytest.skip(str(exc))

    encode_docs = _encoder(embedder, "document")
    encode_query = _encoder(embedder, "query")
    baseline = BaselineFlow(db, suffix="_pdf")
    supa = SupachunkFlow(db, suffix="_pdf")
    baseline.ingest(docs, encode_docs)
    supa.ingest(docs, encode_docs)
    dimensions = len(encode_docs(["probe"])[0])
    ensure_vector_index(baseline.coll, dimensions)
    ensure_vector_index(supa.coll, dimensions)
    vectors = encode_query([q.text for q in queries])
    return {
        "docs": docs,
        "queries": queries,
        "flows": {f.name: f for f in (baseline, supa)},
        "query_vectors": {q.text: v for q, v in zip(queries, vectors, strict=True)},
    }


def test_pdf_corpus_containment_and_pages(pdf: dict[str, Any]) -> None:
    queries = pdf["queries"]
    results = {}
    for name, flow in pdf["flows"].items():
        contained = sum(
            contains_answer(
                flow.assemble(
                    vector_search(flow.coll, pdf["query_vectors"][q.text], TOP_K),
                    BUDGET_TOKENS,
                ),
                q,
            )
            for q in queries
        )
        results[name] = contained / len(queries)
    record(
        f"PDF corpus containment (n={len(queries)})",
        "  ".join(f"{name} {rate:.0%}" for name, rate in results.items()),
    )
    # Page provenance must be real on PDF input.
    supa = pdf["flows"]["supachunk"]
    sample = supa.coll.find_one({"pages": {"$ne": []}})
    assert sample is not None and sample["pages"], "PDF chunks must carry page indexes"


def test_pdf_furniture_is_typed_and_cleaned(pdf: dict[str, Any]) -> None:
    """If Docling typed any furniture, the canonical build must drop it."""
    for doc in pdf["docs"]:
        canonical = build_canonical(doc.items)
        furniture = [
            item.text
            for item in doc.items
            if item.item_type.value in ("page_header", "page_footer", "page_number")
        ]
        for text in furniture:
            assert text not in canonical.text
        removed = canonical.cleaning_report.removals_by_rule
        if furniture:
            assert any(key.startswith("furniture.") for key in removed)
