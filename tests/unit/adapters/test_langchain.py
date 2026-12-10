"""LangChain text splitter adapter round-trip tests (real langchain-text-splitters)."""

from __future__ import annotations

import pytest

from supachunk import CanonicalDocument
from supachunk.adapters.langchain import align_langchain

langchain_text_splitters = pytest.importorskip(
    "langchain_text_splitters", reason="requires supachunk[langchain]"
)


def test_round_trip_langchain(doc: CanonicalDocument) -> None:
    splitter = langchain_text_splitters.RecursiveCharacterTextSplitter(
        chunk_size=80, chunk_overlap=16
    )
    chunks = align_langchain(doc, splitter, doc_id="doc-1")
    assert chunks, "splitter produced no chunks"
    for chunk in chunks:
        # Whatever the splitter did to whitespace, the stored text is the
        # canonical slice.
        assert chunk.span.slice(doc.text) == chunk.display_text
        assert chunk.alignment_confidence in (1.0, 0.99)
    covered = " ".join(c.display_text for c in chunks)
    for needle in ("usage-based", "1M tokens", "Response times"):
        assert needle in covered


def test_whitespace_altering_splitter_still_aligns(doc: CanonicalDocument) -> None:
    """RecursiveCharacterTextSplitter strips whitespace and drops separators
    between chunks; alignment must absorb that."""
    splitter = langchain_text_splitters.CharacterTextSplitter(
        separator="\n\n", chunk_size=60, chunk_overlap=0
    )
    chunks = align_langchain(doc, splitter, doc_id="doc-1")
    assert chunks
    starts = [c.span.start for c in chunks]
    assert starts == sorted(starts)
    assert all(c.span.slice(doc.text) == c.display_text for c in chunks)
