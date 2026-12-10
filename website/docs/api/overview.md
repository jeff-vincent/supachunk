---
id: overview
title: Overview
sidebar_position: 0
---

# API overview

Everything public is importable from the top-level `supachunk` namespace:

```python
from supachunk import (
    # ingest
    ParserItem,
    ItemType,
    build_canonical,
    CanonicalDocument,
    Segment,
    SegmentTable,
    BoundaryIndex,
    CleaningProfile,
    CleaningReport,
    default_cleaner,
    # chunks and alignment
    Chunk,
    Span,
    align,
    AlignConfig,
    # stores
    DocStore,
    DocStoreProtocol,
    SQLiteDocStore,
    MongoDocStore,
    PgvectorDocStore,
    QdrantDocStore,
    ChromaDocStore,
    # query time
    stitch,
    Policy,
    Passage,
    ScoredChunk,
    # errors
    SupachunkError,
    AlignmentError,
    CanonicalHashMismatchError,
    DocumentNotFoundError,
    PayloadError,
)
```

## Modules

| Module | Contents |
| --- | --- |
| [`supachunk.canonical`](./canonical.md) | `build_canonical`, `ParserItem`, `ItemType`, `CanonicalDocument`, `Segment`, `SegmentTable` |
| [`supachunk.cleaning`](./cleaning.md) | `default_cleaner`, `Cleaner`, `CleaningProfile`, `CleaningReport` |
| [`supachunk.spans`](./spans.md) | `Span` |
| [`supachunk.chunk`](./chunk.md) | `Chunk`, payload helpers |
| [`supachunk.ids`](./ids.md) | `chunk_id`, `canonical_hash`, `normalize_for_id`, `ID_SCHEMA_VERSION` |
| [`supachunk.boundaries`](./boundaries.md) | `BoundaryIndex`, `SectionNode`, `build_boundary_index` |
| [`supachunk.adapters`](./adapters.md) | `align`, `AlignConfig`, per-splitter adapters |
| [`supachunk.store`](./store.md) | `DocStoreProtocol` and all store implementations |
| [`supachunk.stitch`](./stitch.md) | `stitch`, `Policy`, `Passage`, `ScoredChunk` |
| [`supachunk.errors`](./errors.md) | exception hierarchy |

The package is fully typed (`py.typed`) and checked with strict mypy.

:::info Status
The v0.1 core is implemented. Chonkie and LangChain adapters and the
pgvector/Qdrant/Chroma stores are stubs pending their milestones — see the
[roadmap](../roadmap.md).
:::
