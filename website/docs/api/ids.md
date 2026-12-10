---
id: ids
title: supachunk.ids
sidebar_position: 5
---

# `supachunk.ids`

Deterministic, versioned identifiers. See [Chunk IDs](../guides/chunk-ids.md) for the
rationale and golden-vector policy.

## `ID_SCHEMA_VERSION`

```python
ID_SCHEMA_VERSION: int = 2
```

Bumped whenever the ID recipe changes. Each version is pinned by golden-vector
tests (`tests/golden/chunk_ids_v*.json`). v2 added the occurrence ordinal.

## `chunk_id`

```python
def chunk_id(
    chunk_text: str,
    doc_canonical_hash: str,
    *,
    occurrence: int = 0,
    schema_version: int = ID_SCHEMA_VERSION,
) -> str
```

`hash(normalize_for_id(chunk_text), doc_canonical_hash, occurrence, schema_version)`.
``occurrence`` is the 0-based ordinal among chunks with identical normalized
text in one document (0 for unique text); schema v1 ignores it. Deterministic
across processes, platforms and library versions (within a schema version).

## `canonical_hash`

```python
def canonical_hash(text: str) -> str
```

Stable content hash of a document's canonical text. Keys the document store and scopes
chunk identity.

## `normalize_for_id`

```python
def normalize_for_id(text: str) -> str
```

The normalization applied to chunk text before hashing — documented and frozen per
schema version. IDs survive cosmetic whitespace differences and nothing else.
