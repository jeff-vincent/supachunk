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

    def __len__(self) -> int:
        raise NotImplementedError

    def slice(self, text: str) -> str:
        """Return ``text[self.start:self.end]``."""
        raise NotImplementedError

    def overlaps(self, other: Span) -> bool:
        """True if the two half-open intervals intersect."""
        raise NotImplementedError

    def touches(self, other: Span) -> bool:
        """True if the intervals overlap or are exactly adjacent."""
        raise NotImplementedError

    def union(self, other: Span) -> Span:
        """Smallest span covering both. Requires ``touches(other)``."""
        raise NotImplementedError

    def gap_to(self, other: Span) -> int:
        """Characters between the two spans; 0 when they overlap or touch."""
        raise NotImplementedError
