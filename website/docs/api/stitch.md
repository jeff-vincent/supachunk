---
id: stitch
title: supachunk.stitch
sidebar_position: 9
---

# `supachunk.stitch`

Query-time passage assembly. See [Stitching](../guides/stitching.md) for the pipeline
walkthrough.

## `stitch`

```python
def stitch(
    hits: Sequence[ScoredChunk | tuple[Chunk, float]],
    store: DocStoreProtocol,
    policy: Policy | None = None,
) -> Sequence[Passage]
```

Groups hits by `(doc_id, canonical_hash)`, unions spans, bridges gaps, snaps to
boundaries, orders, enforces the token budget and renders labels. Raises
[`CanonicalHashMismatchError`](./errors.md) when a hit's hash disagrees with the stored
document.

## `Policy`

```python
@dataclass(frozen=True)
class Policy:
    gap: int = 200
    max_bridged_per_passage: int = 1000
    snap: Literal["sentence", "paragraph", "none"] = "sentence"
    budget_tokens: int = 2000
    label: str = "[{doc} · p.{pages} · §{section}]"
    inline_page_markers: bool = False
    discontinuity_marker: str = "[...]"
    relative_score_floor: float | None = None  # drop hits < floor * best hit score
    max_passages_per_doc: int | None = None  # keep top-N passages per document
    expand_to_budget: bool = False  # grow passages into unused budget
    token_counter: Callable[[str], int] | None = None
```

Field semantics are tabulated in the [stitching guide](../guides/stitching.md#policy-reference).

## `Passage`

```python
@dataclass(frozen=True)
class Passage:
    doc_id: str
    canonical_hash: str
    span: Span
    text: str
    label: str
    pages: tuple[int, ...]
    section_path: tuple[str, ...]
    best_score: float
    source_chunk_ids: tuple[str, ...]
    leading_marker: str = ""   # discontinuity marker, set by stitch()

    def render(self) -> str   # [marker +] label + text, prompt-ready
```

## `ScoredChunk`

```python
@dataclass(frozen=True)
class ScoredChunk:
    chunk: Chunk
    score: float
```

Plain `(Chunk, float)` tuples are accepted anywhere `ScoredChunk` is.

## `DEFAULT_LABEL_TEMPLATE`

```python
DEFAULT_LABEL_TEMPLATE = "[{doc} · p.{pages} · §{section}]"
```

`{pages}` renders PDF page indexes unless printed labels are available; see
[Passages & labels](../concepts/passages-and-labels.md).
