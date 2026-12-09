---
id: errors
title: supachunk.errors
sidebar_position: 10
---

# `supachunk.errors`

All supachunk exceptions derive from `SupachunkError`. The library's policy is to
**fail loudly rather than guess** — none of these are warnings.

```python
class SupachunkError(Exception): ...


class AlignmentError(SupachunkError): ...


class CanonicalHashMismatchError(SupachunkError): ...


class DocumentNotFoundError(SupachunkError): ...


class PayloadError(SupachunkError): ...
```

| Exception | Raised when | Raised by |
| --- | --- | --- |
| `AlignmentError` | a splitter chunk can't be aligned above `min_confidence` | `align`, `align_one` |
| `CanonicalHashMismatchError` | a chunk's `canonical_hash` disagrees with the stored document (stale index, mutated store) | `stitch` |
| `DocumentNotFoundError` | the document store has no entry for a key | all stores |
| `PayloadError` | a payload dict is missing required fields or invalid | `Chunk.from_payload` |

## Handling patterns

```python
from supachunk import AlignmentError, CanonicalHashMismatchError

# ingest: surface misaligned chunks instead of indexing them silently
try:
    chunks = align(doc, splitter(doc.text), doc_id=doc_id)
except AlignmentError:
    log.error("splitter output could not be aligned; check splitter config")
    raise

# query: a hash mismatch means the index is stale for this document
try:
    passages = stitch(hits, store, policy)
except CanonicalHashMismatchError:
    enqueue_reingest(doc_id)
    raise
```
