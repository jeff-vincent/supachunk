"""Document store tests (spec section 7, M4/M5).

Every implementation must satisfy the same protocol contract, so one
parametrized suite covers all of them:

- memory and SQLite always run;
- MongoDB runs against mongomock;
- Qdrant runs against the client's local (``:memory:``) mode;
- Chroma runs against ``EphemeralClient``;
- pgvector runs against a real Postgres when ``SUPACHUNK_TEST_POSTGRES_DSN``
  is set (CI provides a pgvector service container; locally:
  ``docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=pw pgvector/pgvector:pg17``
  then ``export SUPACHUNK_TEST_POSTGRES_DSN=postgresql://postgres:pw@127.0.0.1:5433/postgres``).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from supachunk import (
    CanonicalDocument,
    ChromaDocStore,
    DocStore,
    DocStoreProtocol,
    DocumentNotFoundError,
    MongoDocStore,
    ParserItem,
    PgvectorDocStore,
    QdrantDocStore,
    SQLiteDocStore,
    build_canonical,
)

StoreFactory = Callable[[], DocStoreProtocol]

PG_DSN = os.environ.get("SUPACHUNK_TEST_POSTGRES_DSN")


@pytest.fixture(params=["memory", "sqlite", "mongodb", "qdrant", "chroma", "pgvector"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[DocStoreProtocol]:
    param = request.param
    if param == "memory":
        yield DocStore()
    elif param == "sqlite":
        sqlite_store = SQLiteDocStore(tmp_path / "docs.db")
        yield sqlite_store
        sqlite_store.close()
    elif param == "mongodb":
        mongomock = pytest.importorskip("mongomock")
        client: Any = mongomock.MongoClient()
        yield MongoDocStore(client.get_database("rag"))
    elif param == "qdrant":
        qdrant_client = pytest.importorskip("qdrant_client")
        yield QdrantDocStore(qdrant_client.QdrantClient(":memory:"))
    elif param == "chroma":
        chromadb = pytest.importorskip("chromadb")
        yield ChromaDocStore(chromadb.EphemeralClient())
    else:
        if not PG_DSN:
            pytest.skip("SUPACHUNK_TEST_POSTGRES_DSN not set")
        psycopg = pytest.importorskip("psycopg")
        table = f"supachunk_test_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(PG_DSN) as conn:
            yield PgvectorDocStore(conn, table=table)
            with conn.cursor() as cur:
                cur.execute(f"DROP TABLE IF EXISTS {table}_ids")
                cur.execute(f"DROP TABLE IF EXISTS {table}")
            conn.commit()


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
        store.get_by_hash("not-a-hash")  # malformed
    with pytest.raises(DocumentNotFoundError):
        store.get_by_hash("c" * 64)  # well-formed but absent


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
    mongomock = pytest.importorskip("mongomock")
    client: Any = mongomock.MongoClient()
    db = client.get_database("rag")
    MongoDocStore(db).put("doc-1", doc)
    stored = db["supachunk_documents"].find_one({"_id": doc.canonical_hash})
    assert stored is not None
    assert stored["text"] == doc.text
    mapping = db["supachunk_documents_ids"].find_one({"_id": "doc-1"})
    assert mapping is not None
    assert mapping["canonical_hash"] == doc.canonical_hash
