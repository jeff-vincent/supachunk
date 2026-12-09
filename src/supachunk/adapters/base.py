"""Core alignment: map splitter output strings to spans in canonical text.

Exact match when chunks are verbatim slices; a documented fuzzy fallback with
an ``alignment_confidence`` field; an explicit
:class:`supachunk.errors.AlignmentError` when alignment fails. Pages and
section path come from the segment table by bisect, and a chunk that crosses
a page break carries every page it touches.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from supachunk.canonical import CanonicalDocument
    from supachunk.chunk import Chunk
    from supachunk.spans import Span

__all__ = ["AlignConfig", "align", "align_one"]


@dataclass(frozen=True, slots=True)
class AlignConfig:
    """Alignment tuning.

    ``min_confidence`` is the floor below which the fuzzy fallback raises
    :class:`supachunk.errors.AlignmentError` instead of guessing.
    """

    allow_fuzzy: bool = True
    min_confidence: float = 0.9


def align(
    doc: CanonicalDocument,
    chunk_texts: Iterable[str],
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Align each splitter output string to a span and build full Chunks.

    Consecutive chunks are aligned left-to-right, so repeated text resolves to
    the next unconsumed occurrence. Chunk IDs are computed here via
    :mod:`supachunk.ids`.
    """
    raise NotImplementedError


def align_one(
    canonical_text: str,
    chunk_text: str,
    *,
    search_from: int = 0,
    config: AlignConfig | None = None,
) -> tuple[Span, float]:
    """Align one chunk string; returns ``(span, alignment_confidence)``.

    Exact match first; then the documented fuzzy fallback (whitespace-tolerant
    matching) for splitters that alter whitespace. Raises
    :class:`supachunk.errors.AlignmentError` below ``config.min_confidence``.
    """
    raise NotImplementedError
