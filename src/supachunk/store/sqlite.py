"""Standalone SQLite document store (fallback).

The preferred stores colocate documents with the chunks in your vector
database (see :mod:`supachunk.store.pgvector`, ``qdrant``, ``chroma``). Use
this one when that database cannot hold document blobs and you still need
persistence. Uses only the standard library ``sqlite3`` module, keeping the
zero-dependency guarantee.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from os import PathLike

    from supachunk.canonical import CanonicalDocument

__all__ = ["SQLiteDocStore"]


class SQLiteDocStore:
    """SQLite :class:`supachunk.store.base.DocStoreProtocol` implementation.

    Stores canonical text, segment table and boundary index keyed by
    ``canonical_hash``; rows are immutable once written.
    """

    def __init__(self, path: str | PathLike[str]) -> None:
        raise NotImplementedError

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        raise NotImplementedError

    def get(self, doc_id: str) -> CanonicalDocument:
        raise NotImplementedError

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError
