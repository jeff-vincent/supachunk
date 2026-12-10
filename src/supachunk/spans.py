"""Span: a half-open interval ``[start, end)`` into canonical text.

Spec section 6: ``canonical[start:end]`` yields the text. Spans are the spine
of the library; every chunk and passage records one.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Span"]


@dataclass(frozen=True, slots=True, order=True)
class Span:
    """Half-open interval ``[start, end)`` indexing into one canonical text."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError(f"invalid span: [{self.start}, {self.end})")

    def __len__(self) -> int:
        return self.end - self.start

    def slice(self, text: str) -> str:
        """Return ``text[self.start:self.end]``."""
        return text[self.start : self.end]

    def overlaps(self, other: Span) -> bool:
        """True if the two half-open intervals intersect.

        Empty spans have an empty intersection with everything.
        """
        if self.start == self.end or other.start == other.end:
            return False
        return self.start < other.end and other.start < self.end

    def touches(self, other: Span) -> bool:
        """True if the intervals overlap or are exactly adjacent."""
        return self.start <= other.end and other.start <= self.end

    def union(self, other: Span) -> Span:
        """Smallest span covering both. Requires ``touches(other)``."""
        if not self.touches(other):
            raise ValueError(f"cannot union disjoint spans {self} and {other}")
        return Span(min(self.start, other.start), max(self.end, other.end))

    def gap_to(self, other: Span) -> int:
        """Characters between the two spans; 0 when they overlap or touch."""
        if self.touches(other):
            return 0
        if self.end <= other.start:
            return other.start - self.end
        return self.start - other.end
