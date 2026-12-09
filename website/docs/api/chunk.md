---
id: chunk
title: supachunk.chunk
sidebar_position: 4
---

# `supachunk.chunk`

## `Chunk`

```python
@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    canonical_hash: str
    span: Span
    embed_text: str
    display_text: str
    pages: tuple[int, ...] = ()
    page_labels: tuple[str, ...] = ()
    section_path: tuple[str, ...] = ()
    alignment_confidence: float = 1.0
    flags: frozenset[str] = frozenset()
    metadata: dict[str, Any] = {}
```

See [Chunks](../concepts/chunks.md) for field semantics, in particular
[`embed_text` vs `display_text`](../concepts/chunks.md#embed_text-vs-display_text).

## `Chunk.to_payload`

```python
def to_payload(self) -> dict[str, Any]
```

Flat, JSON-safe dict for a vector-DB payload. Includes
`payload_schema_version` (currently `1`). Key layout per backend is documented in
[Payload mappings](../guides/payloads.md).

## `Chunk.from_payload`

```python
@classmethod
def from_payload(cls, payload: dict[str, Any]) -> Chunk
```

Rebuilds a `Chunk` from `to_payload()` output. Raises
[`PayloadError`](./errors.md) on missing or invalid fields.

## `PAYLOAD_SCHEMA_VERSION`

```python
PAYLOAD_SCHEMA_VERSION: int = 1
```

Written into every payload so stored chunks can be migrated across future layout
changes.
