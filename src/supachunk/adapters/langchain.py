"""LangChain text splitter adapter.

Requires the ``supachunk[langchain]`` extra (``langchain-text-splitters``).
Some LangChain splitters strip or alter whitespace, so the fuzzy fallback in
:func:`supachunk.adapters.base.align_one` matters here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

    from supachunk.adapters.base import AlignConfig
    from supachunk.canonical import CanonicalDocument
    from supachunk.chunk import Chunk

__all__ = ["align_langchain"]


def align_langchain(
    doc: CanonicalDocument,
    splitter: Any,
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Run a LangChain text splitter over ``doc.text`` and align its output."""
    raise NotImplementedError
