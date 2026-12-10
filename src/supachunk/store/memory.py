"""In-memory document store, for development and tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

from supachunk.errors import DocumentNotFoundError

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["DocStore"]


class DocStore:
    """Dict-backed :class:`supachunk.store.base.DocStoreProtocol` implementation."""

    def __init__(self) -> None:
        self._by_hash: dict[str, CanonicalDocument] = {}
        self._hash_by_doc_id: dict[str, str] = {}

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        # Documents are immutable: the first record for a hash wins.
        self._by_hash.setdefault(doc.canonical_hash, doc)
        self._hash_by_doc_id[doc_id] = doc.canonical_hash

    def get(self, doc_id: str) -> CanonicalDocument:
        try:
            return self._by_hash[self._hash_by_doc_id[doc_id]]
        except KeyError:
            raise DocumentNotFoundError(f"no document with doc_id {doc_id!r}") from None

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        try:
            return self._by_hash[canonical_hash]
        except KeyError:
            raise DocumentNotFoundError(
                f"no document with canonical_hash {canonical_hash!r}"
            ) from None
