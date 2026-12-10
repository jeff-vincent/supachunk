"""LangChain text splitter adapter.

The splitter object is passed in, so supachunk itself needs no langchain
import; install langchain-text-splitters (e.g. via the
``supachunk[langchain]`` extra) to build one.

Many LangChain splitters strip whitespace (``strip_whitespace=True`` is the
default) or collapse separators, so alignment regularly exercises the
stripped-exact and fuzzy paths; chunks aligned fuzzily carry
``alignment_confidence`` 0.99.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from supachunk.adapters.base import AlignConfig, align

if TYPE_CHECKING:
    from collections.abc import Sequence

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
    """Run a LangChain text splitter over ``doc.text`` and align its output.

    ``splitter`` is any object exposing ``split_text(str) -> list[str]``
    (``RecursiveCharacterTextSplitter``, ``CharacterTextSplitter``,
    token-based splitters, ...).
    """
    chunk_texts = splitter.split_text(doc.text)
    return align(doc, chunk_texts, doc_id=doc_id, config=config)
