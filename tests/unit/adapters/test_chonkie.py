"""Chonkie adapter round-trip tests (real chonkie)."""

from __future__ import annotations

import pytest

from supachunk import CanonicalDocument
from supachunk.adapters.chonkie import align_chonkie

chonkie = pytest.importorskip("chonkie", reason="requires supachunk[chonkie]")


@pytest.fixture
def chunker():
    return chonkie.RecursiveChunker(chunk_size=24)


def test_round_trip_chonkie(doc: CanonicalDocument, chunker) -> None:
    chunks = align_chonkie(doc, chunker, doc_id="doc-1")
    assert chunks, "chunker produced no chunks"
    for chunk in chunks:
        assert chunk.span.slice(doc.text) == chunk.display_text
        assert chunk.doc_id == "doc-1"
        assert chunk.canonical_hash == doc.canonical_hash
    starts = [c.span.start for c in chunks]
    assert starts == sorted(starts)


def test_trusts_verified_native_indices(doc: CanonicalDocument, chunker) -> None:
    """Chonkie reports verbatim slices with offsets; verification passes and
    every chunk aligns exactly without searching."""
    chunks = align_chonkie(doc, chunker, doc_id="doc-1")
    assert all(c.alignment_confidence == 1.0 for c in chunks)
    raw = chunker.chunk(doc.text)
    assert [(c.span.start, c.span.end) for c in chunks] == [
        (r.start_index, r.end_index) for r in raw
    ]


def test_chonkie_chunks_carry_provenance(doc: CanonicalDocument, chunker) -> None:
    chunks = align_chonkie(doc, chunker, doc_id="doc-1")
    assert all(c.pages for c in chunks)
    assert any(c.section_path == ("2. Support",) for c in chunks)
