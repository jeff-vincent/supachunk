"""Document store interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from supachunk.canonical import CanonicalDocument

__all__ = ["DocStoreProtocol"]


@runtime_checkable
class DocStoreProtocol(Protocol):
    """Interface used by ``stitch()`` to resolve documents at query time.

    Documents are immutable, so lookups may be cached indefinitely
    (spec section 9, "Query").
    """

    def put(self, doc_id: str, doc: CanonicalDocument) -> None:
        """Store a document. Re-putting the same ``canonical_hash`` is a no-op."""
        ...

    def get(self, doc_id: str) -> CanonicalDocument:
        """Fetch a document by key.

        Raises :class:`supachunk.errors.DocumentNotFoundError` when absent.
        """
        ...

    def get_by_hash(self, canonical_hash: str) -> CanonicalDocument:
        """Fetch a document by its canonical hash.

        Raises :class:`supachunk.errors.DocumentNotFoundError` when absent.
        """
        ...
