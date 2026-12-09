---
id: adapters
title: supachunk.adapters
sidebar_position: 7
---

# `supachunk.adapters`

Align any splitter's output to spans in canonical text. See
[Chunking & alignment](../guides/chunking-and-alignment.md) for usage.

## `align`

```python
def align(
    doc: CanonicalDocument,
    chunk_texts: Iterable[str],
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]
```

Aligns each chunk string to a span (left-to-right, so repeated text resolves to the
next unconsumed occurrence), resolves pages and section paths from the segment table,
computes chunk IDs, and returns full `Chunk`s. Raises
[`AlignmentError`](./errors.md) when a chunk cannot be aligned above
`config.min_confidence`.

## `AlignConfig`

```python
@dataclass(frozen=True)
class AlignConfig:
    allow_fuzzy: bool = True
    min_confidence: float = 0.9
```

## `align_one`

```python
def align_one(
    canonical_text: str,
    chunk_text: str,
    *,
    search_from: int = 0,
    config: AlignConfig | None = None,
) -> tuple[Span, float]
```

Single-chunk alignment primitive; returns `(span, alignment_confidence)`. Exact match
first, then a documented whitespace-tolerant fuzzy fallback.

## Per-splitter adapters

Each imports its splitter lazily; install the matching extra.

```python
from supachunk.adapters.semchunk import align_semchunk
from supachunk.adapters.chonkie import align_chonkie
from supachunk.adapters.langchain import align_langchain

align_semchunk(doc, chunker, *, doc_id, config=None)   # semchunk chunker
align_chonkie(doc, chunker, *, doc_id, config=None)    # Chonkie chunker; trusts+verifies native indices
align_langchain(doc, splitter, *, doc_id, config=None) # LangChain text splitter
```
