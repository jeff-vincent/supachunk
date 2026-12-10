"""Chonkie adapter.

The chunker object is passed in, so supachunk itself needs no chonkie import;
install chonkie (e.g. via the ``supachunk[chonkie]`` extra) to build one.

Chonkie chunk objects carry native ``start_index``/``end_index`` offsets.
Those are trusted only after verification against canonical text: when the
indexed slice reproduces the chunk's text exactly, the span is used as-is
(confidence 1.0); otherwise the chunk falls back to normal alignment.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

from supachunk.adapters.base import AlignConfig, align_one, chunk_from_span
from supachunk.spans import Span

if TYPE_CHECKING:
    from collections.abc import Sequence

    from supachunk.canonical import CanonicalDocument
    from supachunk.chunk import Chunk

__all__ = ["align_chonkie"]


def _chunk_text(raw: Any) -> str:
    text = getattr(raw, "text", raw)
    if not isinstance(text, str):
        raise TypeError(f"chonkie chunker returned unsupported chunk type {type(raw)!r}")
    return text


def align_chonkie(
    doc: CanonicalDocument,
    chunker: Any,
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Run a Chonkie chunker over ``doc.text`` and align its output.

    ``chunker`` is any Chonkie chunker instance (``RecursiveChunker``,
    ``TokenChunker``, ...); it is invoked as ``chunker.chunk(doc.text)`` when
    available, else called directly.
    """
    raw_chunks = chunker.chunk(doc.text) if hasattr(chunker, "chunk") else chunker(doc.text)

    chunks: list[Chunk] = []
    cursor = 0
    occurrences: Counter[str] = Counter()
    for raw in raw_chunks:
        text = _chunk_text(raw)
        start = getattr(raw, "start_index", None)
        end = getattr(raw, "end_index", None)
        if (
            isinstance(start, int)
            and isinstance(end, int)
            and 0 <= start <= end <= len(doc.text)
            and doc.text[start:end] == text
        ):
            span, confidence = Span(start, end), 1.0
        else:
            span, confidence = align_one(doc.text, text, search_from=cursor, config=config)
        cursor = span.start + 1
        chunks.append(
            chunk_from_span(
                doc, doc_id=doc_id, span=span, confidence=confidence, occurrences=occurrences
            )
        )
    return chunks
