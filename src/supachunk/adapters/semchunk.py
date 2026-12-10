"""semchunk adapter.

The chunker object is passed in, so supachunk itself needs no semchunk import;
install semchunk (e.g. via the ``supachunk[semchunk]`` extra) to build one.
semchunk returns verbatim slices, so alignment is typically exact.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from supachunk.adapters.base import AlignConfig, align

if TYPE_CHECKING:
    from collections.abc import Sequence

    from supachunk.canonical import CanonicalDocument
    from supachunk.chunk import Chunk

__all__ = ["align_semchunk"]


def align_semchunk(
    doc: CanonicalDocument,
    chunker: Any,
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Run a semchunk chunker over ``doc.text`` and align its output.

    ``chunker`` is the callable returned by ``semchunk.chunkerify(...)``; it is
    called as ``chunker(doc.text)`` and must return a list of chunk strings.
    """
    chunk_texts = chunker(doc.text)
    if chunk_texts and not isinstance(chunk_texts[0], str):
        raise TypeError(
            "semchunk chunker returned non-string chunks; call chunkerify without "
            "offsets/overlap options that change the return type"
        )
    return align(doc, chunk_texts, doc_id=doc_id, config=config)
