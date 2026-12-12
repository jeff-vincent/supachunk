"""Alignment robustness under hostile splitter behaviour, plus identity
edge cases on repetitive text.

Needs neither Docker nor the embedding model.
"""

from __future__ import annotations

import re
import time
from collections import Counter

import pytest
from corpus import SAFETY_WARNING, build_corpus
from flows import make_chunker
from recording import record

from supachunk import AlignConfig, AlignmentError, align, build_canonical
from supachunk.adapters.semchunk import align_semchunk

pytestmark = pytest.mark.benchmark

WHITESPACE_MANGLERS = {
    "strip": str.strip,
    "newlines_to_spaces": lambda s: s.replace("\n", " "),
    "double_spaces": lambda s: s.replace(" ", "  "),
    "tabs": lambda s: s.replace(" ", "\t"),
    "surrounding_newlines": lambda s: f"\n{s}\n",
}


@pytest.fixture(scope="module")
def corpus_docs() -> list:
    docs, _ = build_corpus(num_docs=10)
    return docs


def test_whitespace_mangling_splitters_always_align(corpus_docs: list) -> None:
    """Simulates LangChain-style splitters that alter whitespace: every chunk
    must still align, and confidence must stay high."""
    chunker = make_chunker()
    aligned = 0
    total = 0
    confidences: list[float] = []
    per_mangler_failures: Counter[str] = Counter()
    for doc in corpus_docs:
        canonical = build_canonical(doc.items)
        raw_chunks = chunker(canonical.text)
        for name, mangle in WHITESPACE_MANGLERS.items():
            mangled = [mangle(c) for c in raw_chunks]
            total += len(mangled)
            try:
                chunks = align(canonical, mangled, doc_id=doc.doc_id)
            except AlignmentError:
                per_mangler_failures[name] += 1
                continue
            aligned += len(chunks)
            confidences.extend(c.alignment_confidence for c in chunks)

    success = aligned / total
    record(
        "fuzzy alignment under whitespace mangling",
        f"success {success:.1%}  mean confidence {sum(confidences) / len(confidences):.3f}  "
        f"min {min(confidences):.3f}",
    )
    assert not per_mangler_failures, dict(per_mangler_failures)
    assert success == 1.0
    assert min(confidences) >= 0.99


def test_content_corruption_fails_loudly(corpus_docs: list) -> None:
    """A splitter that rewrites words (not whitespace) must raise, not guess."""
    doc = corpus_docs[0]
    canonical = build_canonical(doc.items)
    chunk = make_chunker()(canonical.text)[0]
    corrupted = re.sub(r"\b\w{6,}\b", "REWRITTEN", chunk)
    with pytest.raises(AlignmentError):
        align(canonical, [corrupted], doc_id=doc.doc_id)


def test_low_confidence_threshold_is_respected(corpus_docs: list) -> None:
    doc = corpus_docs[0]
    canonical = build_canonical(doc.items)
    chunk = make_chunker()(canonical.text)[0]
    heavily_padded = chunk.replace(" ", " " * 40)
    with pytest.raises(AlignmentError):
        align(
            canonical,
            [heavily_padded],
            doc_id=doc.doc_id,
            config=AlignConfig(min_confidence=0.995),
        )


def test_duplicate_text_gets_distinct_ids_via_occurrence_ordinals(corpus_docs: list) -> None:
    """The safety warning appears twice per document. Schema-v2 IDs include an
    occurrence ordinal, so identical text no longer collides — chunk_id-keyed
    upserts keep every location. Benchmark finding, fixed in the library."""
    chunker = make_chunker()
    repeated_chunks = 0
    total = 0
    for doc in corpus_docs:
        canonical = build_canonical(doc.items)
        chunks = align_semchunk(canonical, chunker, doc_id=doc.doc_id)
        total += len(chunks)
        ids = [c.chunk_id for c in chunks]
        assert len(ids) == len(set(ids)), "chunk_id collision despite ordinals"
        texts = Counter(" ".join(c.display_text.split()) for c in chunks)
        repeated_chunks += sum(count - 1 for count in texts.values() if count > 1)
    assert repeated_chunks > 0, "corpus should contain repeated boilerplate"
    record(
        "repeated-text chunks with distinct ids",
        f"{repeated_chunks}/{total} chunks ({repeated_chunks / total:.1%}) — no collisions",
    )
    assert SAFETY_WARNING  # documents why repeats exist


CONTENT_MANGLERS = {
    "dropped_commas": lambda s: s.replace(",", ""),
    "bullet_prefix": lambda s: f"- {s}",
    "rejoined_hyphenation": lambda s: s.replace("-", ""),
    "ellipsis_truncation": lambda s: s[: max(10, len(s) - 15)] + "\u2026",
}


def test_content_mangling_splitters_fail_loudly_not_silently(corpus_docs: list) -> None:
    """Splitters that rewrite *content* (not whitespace) are outside the fuzzy
    fallback's contract: tokens no longer match verbatim. The guarantee under
    test is explicit failure — never a silently wrong span. Widening the
    fallback to tolerate normalizations like these is a recorded improvement
    opportunity."""
    doc = corpus_docs[0]
    canonical = build_canonical(doc.items)
    start = canonical.text.index("The ")  # intro sentence: has hyphens and commas
    base = canonical.text[start : start + 170]
    outcomes = {}
    for name, mangle in CONTENT_MANGLERS.items():
        mangled = mangle(base)
        assert mangled != base, f"mangler {name} was a no-op; pick a different base"
        try:
            chunks = align(canonical, [mangled], doc_id=doc.doc_id)
        except AlignmentError:
            outcomes[name] = "loud-failure"
        else:
            # If it aligned anyway, the span must reproduce real canonical text.
            assert chunks[0].display_text in canonical.text
            outcomes[name] = f"aligned@{chunks[0].alignment_confidence:.2f}"
    record(
        "content-mangling splitters",
        "  ".join(f"{k}={v}" for k, v in outcomes.items()) + "  <- improvement opportunity",
    )
    assert all(v == "loud-failure" for v in outcomes.values()), outcomes


def test_alignment_throughput(corpus_docs: list) -> None:
    chunker = make_chunker()
    canonicals = [build_canonical(doc.items) for doc in corpus_docs]
    chunk_lists = [chunker(c.text) for c in canonicals]
    started = time.perf_counter()
    total = 0
    for doc, canonical, chunk_texts in zip(corpus_docs, canonicals, chunk_lists, strict=True):
        total += len(align(canonical, chunk_texts, doc_id=doc.doc_id))
    elapsed = time.perf_counter() - started
    record(
        "alignment throughput",
        f"{total / elapsed:,.0f} chunks/s ({total} chunks in {elapsed * 1000:.1f}ms)",
    )
    assert total / elapsed > 1000, "exact alignment should exceed 1k chunks/s"
