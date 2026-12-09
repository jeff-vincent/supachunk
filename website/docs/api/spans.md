---
id: spans
title: supachunk.spans
sidebar_position: 3
---

# `supachunk.spans`

## `Span`

A half-open interval `[start, end)` into one canonical text. Frozen, ordered, hashable.

```python
@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int

    def __len__(self) -> int                 # end - start
    def slice(self, text: str) -> str        # text[start:end]
    def overlaps(self, other: Span) -> bool  # intervals intersect
    def touches(self, other: Span) -> bool   # overlap or exact adjacency
    def union(self, other: Span) -> Span     # smallest cover; requires touches()
    def gap_to(self, other: Span) -> int     # chars between; 0 when touching
```

Invariants: `0 <= start <= end`; construction validates.

```python
Span(0, 10).touches(Span(10, 20))  # True  (half-open adjacency)
Span(0, 10).overlaps(Span(10, 20))  # False
Span(0, 10).union(Span(10, 20))  # Span(0, 20)
Span(0, 10).gap_to(Span(15, 20))  # 5
```
