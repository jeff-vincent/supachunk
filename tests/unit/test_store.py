"""Document store tests (spec section 7, M4).

All implementations must satisfy the same protocol contract; colocated stores
(pgvector, Qdrant, Chroma) are exercised against their real clients only when
those packages are installed.
"""

from __future__ import annotations

import pytest


@pytest.mark.skip(reason="M4 scaffold: document stores not implemented yet")
class TestProtocolContract:
    def test_put_get_round_trip_memory(self) -> None:
        raise NotImplementedError

    def test_put_get_round_trip_sqlite(self, tmp_path) -> None:
        raise NotImplementedError

    def test_get_by_hash(self) -> None:
        raise NotImplementedError

    def test_missing_document_raises(self) -> None:
        raise NotImplementedError

    def test_documents_are_immutable(self) -> None:
        """Re-putting a different document under the same hash must not mutate."""
        raise NotImplementedError


@pytest.mark.skip(reason="M4 scaffold: colocated stores not implemented yet")
class TestColocatedStores:
    """Each store wraps a caller-supplied client; supachunk opens no connections."""

    def test_pgvector_round_trip_with_passed_connection(self) -> None:
        pytest.importorskip("psycopg", reason="needs a Postgres driver to build a client")
        raise NotImplementedError

    def test_mongodb_round_trip_with_passed_database(self) -> None:
        pytest.importorskip("pymongo", reason="needs pymongo to build a client")
        raise NotImplementedError

    def test_qdrant_round_trip_with_passed_client(self) -> None:
        pytest.importorskip("qdrant_client", reason="needs qdrant-client to build a client")
        raise NotImplementedError

    def test_chroma_round_trip_with_passed_client(self) -> None:
        pytest.importorskip("chromadb", reason="needs chromadb to build a client")
        raise NotImplementedError
