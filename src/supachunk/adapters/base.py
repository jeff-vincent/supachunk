"""Core alignment: map splitter output strings to spans in canonical text.

Exact match when chunks are verbatim slices; a documented fuzzy fallback with
an ``alignment_confidence`` field; an explicit
:class:`supachunk.errors.AlignmentError` when alignment fails. Pages and
section path come from the segment table by bisect, and a chunk that crosses
a page break carries every page it touches.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from supachunk.chunk import Chunk
from supachunk.errors import AlignmentError
from supachunk.ids import chunk_id as _chunk_id
from supachunk.ids import normalize_for_id
from supachunk.spans import Span

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from supachunk.canonical import CanonicalDocument

__all__ = ["AlignConfig", "align", "align_one", "chunk_from_span"]

#: Confidence assigned to fuzzy matches. The fallback matches the chunk's
#: exact token sequence with flexible whitespace, so the only divergence is
#: whitespace; below 1.0 to signal non-verbatim alignment, high because the
#: content is identical by construction.
WHITESPACE_FUZZY_CONFIDENCE = 0.99


@dataclass(frozen=True, slots=True)
class AlignConfig:
    """Alignment tuning.

    ``min_confidence`` is the floor below which the fuzzy fallback raises
    :class:`supachunk.errors.AlignmentError` instead of guessing.
    """

    allow_fuzzy: bool = True
    min_confidence: float = 0.9


_DEFAULT_CONFIG = AlignConfig()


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
    cfg = config if config is not None else _DEFAULT_CONFIG
    if not chunk_text.strip():
        raise AlignmentError("cannot align an empty or whitespace-only chunk")

    idx = canonical_text.find(chunk_text, search_from)
    if idx >= 0:
        return Span(idx, idx + len(chunk_text)), 1.0

    stripped = chunk_text.strip()
    idx = canonical_text.find(stripped, search_from)
    if idx >= 0:
        return Span(idx, idx + len(stripped)), 1.0

    if not cfg.allow_fuzzy:
        raise AlignmentError(
            f"no exact match for chunk starting {stripped[:40]!r} and fuzzy alignment is disabled"
        )

    # Fuzzy fallback: match the chunk's non-whitespace tokens with any
    # whitespace between them.
    pattern = re.compile(r"\s+".join(re.escape(token) for token in stripped.split()))
    match = pattern.search(canonical_text, search_from)
    if match is None:
        raise AlignmentError(f"could not align chunk starting {stripped[:40]!r}")

    span = Span(match.start(), match.end())
    confidence = WHITESPACE_FUZZY_CONFIDENCE
    if confidence < cfg.min_confidence:
        raise AlignmentError(
            f"alignment confidence {confidence:.3f} below minimum "
            f"{cfg.min_confidence} for chunk starting {stripped[:40]!r}"
        )
    return span, confidence


def align(
    doc: CanonicalDocument,
    chunk_texts: Iterable[str],
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Align each splitter output string to a span and build full Chunks.

    Consecutive chunks are aligned left-to-right, so repeated text resolves to
    the next unconsumed occurrence. Overlapping chunkers are supported: the
    search cursor only requires each chunk to start after the previous chunk's
    start. Chunk IDs are computed here via :mod:`supachunk.ids`.
    """
    chunks: list[Chunk] = []
    cursor = 0
    occurrences: Counter[str] = Counter()
    for text in chunk_texts:
        span, confidence = align_one(doc.text, text, search_from=cursor, config=config)
        cursor = span.start + 1
        chunks.append(
            chunk_from_span(
                doc, doc_id=doc_id, span=span, confidence=confidence, occurrences=occurrences
            )
        )
    return chunks


def chunk_from_span(
    doc: CanonicalDocument,
    *,
    doc_id: str,
    span: Span,
    confidence: float = 1.0,
    occurrences: Counter[str] | None = None,
) -> Chunk:
    """Build a full Chunk for a known span: canonical slice, provenance by
    bisect, deterministic ID. Used by :func:`align` and by adapters whose
    splitters report native offsets.

    ``occurrences`` tracks identical normalized texts already seen in this
    document (mutated in place) so repeated chunks get distinct, edit-stable
    IDs; pass one Counter per document when building several chunks.
    """
    display_text = span.slice(doc.text)
    normalized = normalize_for_id(display_text)
    occurrence = 0
    if occurrences is not None:
        occurrence = occurrences[normalized]
        occurrences[normalized] += 1
    segments = doc.segments.segments_in(span)
    labels: list[str] = []
    for seg in segments:
        if seg.page_label is not None and seg.page_label not in labels:
            labels.append(seg.page_label)
    section_path = segments[0].section_path if segments else ()
    return Chunk(
        chunk_id=_chunk_id(display_text, doc.canonical_hash, occurrence=occurrence),
        doc_id=doc_id,
        canonical_hash=doc.canonical_hash,
        span=span,
        embed_text=display_text,
        display_text=display_text,
        pages=tuple(doc.segments.pages_in(span)),
        page_labels=tuple(labels),
        section_path=section_path,
        alignment_confidence=confidence,
    )
