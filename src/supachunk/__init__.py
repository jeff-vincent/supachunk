"""supachunk: span-tracked RAG preprocessing.

Public API (spec section 8)::

    from supachunk import build_canonical, align, stitch, DocStore, Policy, Chunk
"""

from __future__ import annotations

from supachunk.adapters import AlignConfig, align
from supachunk.boundaries import BoundaryIndex
from supachunk.canonical import (
    CanonicalDocument,
    ItemType,
    ParserItem,
    Segment,
    SegmentTable,
    build_canonical,
)
from supachunk.chunk import Chunk
from supachunk.cleaning import (
    CleaningProfile,
    CleaningReport,
    HyphenationVocabulary,
    build_hyphenation_vocabulary,
    default_cleaner,
)
from supachunk.errors import (
    AlignmentError,
    CanonicalHashMismatchError,
    DocumentNotFoundError,
    PayloadError,
    SupachunkError,
)
from supachunk.spans import Span
from supachunk.stitch import Passage, Policy, ScoredChunk, stitch
from supachunk.store import (
    ChromaDocStore,
    DocStore,
    DocStoreProtocol,
    MongoDocStore,
    PgvectorDocStore,
    QdrantDocStore,
    SQLiteDocStore,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # Ingest
    "ParserItem",
    "ItemType",
    "build_canonical",
    "CanonicalDocument",
    "Segment",
    "SegmentTable",
    "BoundaryIndex",
    "CleaningProfile",
    "CleaningReport",
    "HyphenationVocabulary",
    "build_hyphenation_vocabulary",
    "default_cleaner",
    # Chunks and alignment
    "Chunk",
    "Span",
    "align",
    "AlignConfig",
    # Stores (colocated with your vector DB; memory for dev, SQLite standalone)
    "PgvectorDocStore",
    "MongoDocStore",
    "QdrantDocStore",
    "ChromaDocStore",
    "DocStore",
    "DocStoreProtocol",
    "SQLiteDocStore",
    # Query time
    "stitch",
    "Policy",
    "Passage",
    "ScoredChunk",
    # Errors
    "SupachunkError",
    "AlignmentError",
    "CanonicalHashMismatchError",
    "DocumentNotFoundError",
    "PayloadError",
]
