"""Re-embedding cost after document edits — with honest controls.

What this measures: how many chunk vectors must be recomputed after a
realistic edit, under three identity schemes:

- positional ``(doc_id, seq)`` identity (the naive default);
- content-hash identity bolted onto the same naive chunks (a fair control:
  anyone can hash chunk text — supachunk just does it by default, correctly
  normalized and occurrence-disambiguated);
- supachunk identity (normalized text + occurrence ordinal).

Two edit positions: mid-document (value change) and a *top-of-document*
insertion, which is where positional identity cascades worst.

Needs neither Docker nor the embedding model.
"""

from __future__ import annotations

import pytest
from corpus import BenchDoc, build_corpus, edited_copy
from flows import make_chunker
from recording import record

from supachunk import ParserItem, build_canonical
from supachunk.adapters.semchunk import align_semchunk
from supachunk.ids import normalize_for_id

pytestmark = pytest.mark.benchmark


def top_edited_copy(doc: BenchDoc) -> BenchDoc:
    """Insert a brand-new first paragraph, shifting every later position."""
    notice = "URGENT FIELD NOTICE: review bulletin FN-77 before any work on this equipment."
    items = list(doc.items)
    items.insert(0, ParserItem(notice))
    raw = [f"{notice}\n{doc.raw_pages[0]}", *doc.raw_pages[1:]]
    return BenchDoc(doc_id=doc.doc_id, product=doc.product, items=items, raw_pages=raw)


def _naive_chunks(doc: BenchDoc) -> list[str]:
    return make_chunker()("\n".join(doc.raw_pages))


def _positional_fraction(old: list[str], new: list[str]) -> float:
    unchanged = sum(1 for i, text in enumerate(new) if i < len(old) and old[i] == text)
    return 1 - unchanged / len(new)


def _content_hash_fraction(old: list[str], new: list[str]) -> float:
    old_set = {normalize_for_id(t) for t in old}
    unchanged = sum(1 for t in new if normalize_for_id(t) in old_set)
    return 1 - unchanged / len(new)


def _supachunk_fraction(doc: BenchDoc, edited: BenchDoc) -> float:
    chunker = make_chunker()
    old = align_semchunk(build_canonical(doc.items), chunker, doc_id=doc.doc_id)
    new = align_semchunk(build_canonical(edited.items), chunker, doc_id=doc.doc_id)
    old_keys = {(normalize_for_id(c.embed_text)) for c in old}
    unchanged = sum(1 for c in new if normalize_for_id(c.embed_text) in old_keys)
    return 1 - unchanged / len(new)


@pytest.mark.parametrize(
    ("label", "edit"),
    [("mid-doc value edit", edited_copy), ("top-of-doc insertion", top_edited_copy)],
)
def test_reembedding_cost_by_identity_scheme(label: str, edit) -> None:
    docs, _ = build_corpus(num_docs=4)
    positional, content_hash, supa = [], [], []
    for doc in docs:
        edited = edit(doc)
        old, new = _naive_chunks(doc), _naive_chunks(edited)
        positional.append(_positional_fraction(old, new))
        content_hash.append(_content_hash_fraction(old, new))
        supa.append(_supachunk_fraction(doc, edited))

    def mean(values: list[float]) -> float:
        return sum(values) / len(values)

    record(
        f"re-embed after {label}",
        f"positional {mean(positional):.0%}  "
        f"content-hash-naive {mean(content_hash):.0%}  supachunk {mean(supa):.0%}",
    )
    # The honest claim: the win comes from content addressing, not magic.
    # supachunk must match (or beat) the bolt-on content-hash control and
    # decisively beat positional identity on the cascading top edit.
    assert mean(supa) <= mean(content_hash) + 0.05, (supa, content_hash)
    assert mean(supa) < mean(positional), (supa, positional)


def test_unchanged_document_reingests_to_identical_ids() -> None:
    docs, _ = build_corpus(num_docs=2)
    chunker = make_chunker()
    for doc in docs:
        first = align_semchunk(build_canonical(doc.items), chunker, doc_id=doc.doc_id)
        second = align_semchunk(build_canonical(doc.items), chunker, doc_id=doc.doc_id)
        assert [c.chunk_id for c in first] == [c.chunk_id for c in second]
        assert len({c.chunk_id for c in first}) == len(first)  # v2: no collisions
