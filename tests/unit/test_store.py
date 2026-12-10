"""Document store tests (spec section 7, M4).

All implementations must satisfy the same protocol contract. The MongoDB store
is exercised against mongomock (API-compatible with pymongo); colocated stores
for other backends are still stubs.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from supachunk import (
    CanonicalDocument,
    DocStore,
    DocStoreProtocol,
    DocumentNotFoundError,
    MongoDocStore,
    ParserItem,
    SQLiteDocStore,
    build_canonical,
)

mongomock = pytest.importorskip("mongomock")

StoreFactory = Callable[[], DocStoreProtocol]


@pytest.fixture(params=["memory", "sqlite", "mongodb"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[DocStoreProtocol]:
    if request.param == "memory":
        yield DocStore()
    elif request.param == "sqlite":
        sqlite_store = SQLiteDocStore(tmp_path / "docs.db")
        yield sqlite_store
        sqlite_store.close()
    else:
        client: Any = mongomock.MongoClient()
        yield MongoDocStore(client.get_database("rag"))


@pytest.fixture
def other_doc() -> CanonicalDocument:
    return build_canonical([ParserItem("A completely different document.")])


def assert_documents_equal(a: CanonicalDocument, b: CanonicalDocument) -> None:
    assert a.text == b.text
    assert a.canonical_hash == b.canonical_hash
    assert a.segments == b.segments
    assert a.cleaning_report.removals_by_rule == b.cleaning_report.removals_by_rule
    assert a.boundary_index == b.boundary_index


def test_put_get_round_trip(store: DocStoreProtocol, doc: CanonicalDocument) -> None:
    store.put("doc-1", doc)
    assert_documents_equal(store.get("doc-1"), doc)


def test_get_by_hash(store: DocStoreProtocol, doc: CanonicalDocument) -> None:
    store.put("doc-1", doc)
    assert_documents_equal(store.get_by_hash(doc.canonical_hash), doc)


def test_missing_document_raises(store: DocStoreProtocol) -> None:
    with pytest.raises(DocumentNotFoundError):
        store.get("missing")
    with pytest.raises(DocumentNotFoundError):
        store.get_by_hash("not-a-hash")


def test_documents_are_immutable(
    store: DocStoreProtocol, doc: CanonicalDocument, other_doc: CanonicalDocument
) -> None:
    store.put("doc-1", doc)
    store.put("doc-1", doc)  # same version again: no-op
    assert_documents_equal(store.get("doc-1"), doc)
    # The original version stays reachable by hash forever.
    store.put("doc-1", other_doc)  # re-ingest with changed content
    assert_documents_equal(store.get_by_hash(doc.canonical_hash), doc)


def test_reingest_repoints_doc_id(
    store: DocStoreProtocol, doc: CanonicalDocument, other_doc: CanonicalDocument
) -> None:
    store.put("doc-1", doc)
    store.put("doc-1", other_doc)
    assert_documents_equal(store.get("doc-1"), other_doc)


def test_two_doc_ids_may_share_one_document(
    store: DocStoreProtocol, doc: CanonicalDocument
) -> None:
    store.put("doc-a", doc)
    store.put("doc-b", doc)
    assert_documents_equal(store.get("doc-a"), store.get("doc-b"))


def test_sqlite_store_persists_across_connections(tmp_path: Path, doc: CanonicalDocument) -> None:
    path = tmp_path / "docs.db"
    first = SQLiteDocStore(path)
    first.put("doc-1", doc)
    first.close()
    second = SQLiteDocStore(path)
    try:
        assert_documents_equal(second.get("doc-1"), doc)
    finally:
        second.close()


def test_mongo_store_shares_database_with_chunks(doc: CanonicalDocument) -> None:
    """Colocation: canonical docs land in the caller's database, by hash."""
    client: Any = mongomock.MongoClient()
    db = client.get_database("rag")
    MongoDocStore(db).put("doc-1", doc)
    stored = db["supachunk_documents"].find_one({"_id": doc.canonical_hash})
    assert stored is not None
    assert stored["text"] == doc.text
    mapping = db["supachunk_documents_ids"].find_one({"_id": "doc-1"})
    assert mapping is not None
    assert mapping["canonical_hash"] == doc.canonical_hash
