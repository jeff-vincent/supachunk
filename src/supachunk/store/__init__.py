"""Document store: canonical text, segment table and boundary index by hash.

Spec section 7 (P0): documents are immutable, keyed by ``canonical_hash``
(addressed via a caller-chosen key such as ``doc_id``), with in-memory and
SQLite implementations.
"""

from __future__ import annotations

from supachunk.store.base import DocStoreProtocol
from supachunk.store.memory import DocStore
from supachunk.store.sqlite import SQLiteDocStore

__all__ = ["DocStore", "DocStoreProtocol", "SQLiteDocStore"]
