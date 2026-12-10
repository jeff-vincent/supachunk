"""Chunk-identity stability across re-ingest: what fraction of the corpus
must be re-embedded after one realistic document edit?

supachunk chunk IDs are version-scoped (they include ``canonical_hash``), so
re-embedding reuse is measured on the content component — the normalized
embed text, which is what an embedding cache keys on. The naive baseline keys
vectors positionally by ``(doc_id, seq)``, so reuse requires the same text at
the same position.

Needs neither Docker nor the embedding model.
"""

from __future__ import annotations

import pytest
from corpus import BenchDoc, build_corpus, edited_copy
from flows import make_chunker

from conftest import record
from supachunk import build_canonical
from supachunk.adapters.semchunk import align_semchunk
from supachunk.ids import normalize_for_id

pytestmark = pytest.mark.benchmark


def _baseline_reembed_fraction(doc: BenchDoc, edited: BenchDoc) -> float:
    chunker = make_chunker()
    old = chunker("\n".join(doc.raw_pages))
    new = chunker("\n".join(edited.raw_pages))
    unchanged = sum(1 for i, text in enumerate(new) if i < len(old) and old[i] == text)
    return 1 - unchanged / len(new)


def _supachunk_reembed_fraction(doc: BenchDoc, edited: BenchDoc) -> float:
    chunker = make_chunker()
    old_chunks = align_semchunk(build_canonical(doc.items), chunker, doc_id=doc.doc_id)
    new_chunks = align_semchunk(build_canonical(edited.items), chunker, doc_id=doc.doc_id)
    old_content = {normalize_for_id(c.embed_text) for c in old_chunks}
    unchanged = sum(1 for c in new_chunks if normalize_for_id(c.embed_text) in old_content)
    return 1 - unchanged / len(new_chunks)


def test_edit_cost_is_local_for_supachunk() -> None:
    docs, _ = build_corpus(num_docs=4)
    base_fracs = []
    supa_fracs = []
    for doc in docs:
        edited = edited_copy(doc)
        base_fracs.append(_baseline_reembed_fraction(doc, edited))
        supa_fracs.append(_supachunk_reembed_fraction(doc, edited))
    base = sum(base_fracs) / len(base_fracs)
    supa = sum(supa_fracs) / len(supa_fracs)
    record(
        "re-embed needed after one edit",
        f"baseline {base:.0%} of chunks  supachunk {supa:.0%} of chunks",
    )
    assert supa < base, (supa, base)


def test_unchanged_document_reingests_to_identical_ids() -> None:
    docs, _ = build_corpus(num_docs=2)
    chunker = make_chunker()
    for doc in docs:
        first = align_semchunk(build_canonical(doc.items), chunker, doc_id=doc.doc_id)
        second = align_semchunk(build_canonical(doc.items), chunker, doc_id=doc.doc_id)
        assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
