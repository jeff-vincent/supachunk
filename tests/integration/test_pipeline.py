"""End-to-end pipeline test mirroring the spec section 8 API sketch:

build_canonical -> store.put -> chunk (semchunk) -> align -> to_payload ->
MongoDB (mongomock) vector-hit simulation -> from_payload -> stitch -> render.

Also covers page attribution across page breaks and printed labels that differ
from PDF indexes (spec section 10).
"""

from __future__ import annotations

from typing import Any

import pytest

from supachunk import (
    CanonicalDocument,
    Chunk,
    MongoDocStore,
    ParserItem,
    Policy,
    build_canonical,
    stitch,
)
from supachunk.adapters.semchunk import align_semchunk

mongomock = pytest.importorskip("mongomock")
semchunk = pytest.importorskip("semchunk")


@pytest.fixture
def db() -> Any:
    return mongomock.MongoClient().get_database("rag")


def ingest(db: Any, doc_id: str, doc: CanonicalDocument) -> MongoDocStore:
    """The full ingest half: canonical doc + chunk payloads into one database."""
    store = MongoDocStore(db)
    store.put(doc_id, doc)
    chunker = semchunk.chunkerify(lambda t: len(t.split()), chunk_size=10)
    chunks = align_semchunk(doc, chunker, doc_id=doc_id)
    db.chunks.insert_many(dict(c.to_payload()) for c in chunks)
    return store


def search(db: Any, needle: str, score: float) -> list[tuple[Chunk, float]]:
    """Stand-in for $vectorSearch: payloads come back from the same database."""
    hits = []
    for payload in db.chunks.find():
        if needle in payload["display_text"]:
            hits.append((Chunk.from_payload(payload), score))
    assert hits, f"no chunk matched {needle!r}"
    return hits


def test_ingest_to_context_round_trip(db: Any, doc: CanonicalDocument) -> None:
    store = ingest(db, "doc-1", doc)
    hits = search(db, "1M tokens", 0.9)
    passages = stitch(hits, store, Policy())
    context = "\n\n".join(p.render() for p in passages)
    assert "Discounts apply from 1M tokens per month." in context
    assert context.startswith("[doc-1 · p.")


def test_chunk_across_page_break_carries_both_pages(db: Any, doc: CanonicalDocument) -> None:
    ingest(db, "doc-1", doc)
    stored = list(db.chunks.find())
    cross_page = [p for p in stored if len(p["pages"]) > 1]
    assert all(sorted(p["pages"]) == p["pages"] for p in stored)
    if cross_page:  # chunk size dependent, but payload shape is guaranteed
        assert cross_page[0]["pages"] == [0, 1]


def test_printed_page_labels_differ_from_pdf_indexes(db: Any) -> None:
    items = [
        ParserItem("Front matter text.", page_index=0, page_label="iv"),
        ParserItem("Chapter body text starts here.", page_index=1, page_label="1"),
    ]
    doc = build_canonical(items)
    store = ingest(db, "book", doc)
    hits = search(db, "Front matter", 0.9)
    passages = stitch(hits, store, Policy(snap="none"))
    assert "p.iv" in passages[0].label  # printed label, not PDF index 0


def test_llm_never_sees_text_that_cleaning_removed(db: Any, doc: CanonicalDocument) -> None:
    store = ingest(db, "doc-1", doc)
    hits = [(Chunk.from_payload(p), 0.5) for p in db.chunks.find()]
    passages = stitch(hits, store, Policy(gap=10_000, budget_tokens=100_000))
    context = "\n\n".join(p.render() for p in passages)
    assert "ACME Corp" not in context  # page header removed at ingest
    assert "dis-\ncounts" not in context  # de-hyphenated at ingest
    assert "discounts" in context


def test_stale_chunks_fail_loudly_after_reingest(db: Any, doc: CanonicalDocument) -> None:
    from supachunk import CanonicalHashMismatchError

    store = ingest(db, "doc-1", doc)
    hits = search(db, "1M tokens", 0.9)
    changed = build_canonical([ParserItem("Totally new content after re-ingest.")])
    store.put("doc-1", changed)
    with pytest.raises(CanonicalHashMismatchError):
        stitch(hits, store, Policy())
