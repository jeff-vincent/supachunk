"""In-memory document store, for development and tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["DocStore"]


class DocStore:
    """Dict-backed :class:`supachunk.store.base.DocStoreProtocol` implementation."""

    def __init__(self) -> None:
        raise NotImplementedError

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        raise NotImplementedError

    def get(self, doc_id: str) -> CanonicalDocument:
        raise NotImplementedError

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        raise NotImplementedError
