"""semchunk adapter round-trip tests (spec section 10)."""

from __future__ import annotations

import pytest

from supachunk import CanonicalDocument
from supachunk.adapters.semchunk import align_semchunk

semchunk = pytest.importorskip("semchunk", reason="requires supachunk[semchunk]")


def word_counter(text: str) -> int:
    return len(text.split())


def test_round_trip_semchunk(doc: CanonicalDocument) -> None:
    chunker = semchunk.chunkerify(word_counter, chunk_size=8)
    chunks = align_semchunk(doc, chunker, doc_id="doc-1")
    assert chunks, "chunker produced no chunks"
    for chunk in chunks:
        # Every chunk is a verbatim slice of canonical text.
        assert chunk.span.slice(doc.text) == chunk.display_text
        assert chunk.alignment_confidence == 1.0
    starts = [c.span.start for c in chunks]
    assert starts == sorted(starts)


def test_semchunk_chunks_carry_provenance(doc: CanonicalDocument) -> None:
    chunker = semchunk.chunkerify(word_counter, chunk_size=8)
    chunks = align_semchunk(doc, chunker, doc_id="doc-1")
    assert all(c.pages for c in chunks)
    assert any(c.section_path == ("2. Support",) for c in chunks)


def test_semchunk_coverage_includes_all_body_text(doc: CanonicalDocument) -> None:
    chunker = semchunk.chunkerify(word_counter, chunk_size=8)
    chunks = align_semchunk(doc, chunker, doc_id="doc-1")
    covered = "".join(c.display_text for c in chunks)
    # Key content survives chunking end to end.
    for needle in ("usage-based", "1M tokens", "Response times"):
        assert needle in covered


def test_non_string_chunker_output_is_rejected(doc: CanonicalDocument) -> None:
    def bad_chunker(text: str) -> list[tuple[str, int]]:
        return [("chunk", 0)]

    with pytest.raises(TypeError):
        align_semchunk(doc, bad_chunker, doc_id="d")
