"""Stitching tests (spec section 10).

Cases: overlapping, adjacent, gap-bridged, footnote-blocked and cross-document,
plus budget and ordering behaviour.
"""

from __future__ import annotations

import pytest

from supachunk import (
    CanonicalDocument,
    CanonicalHashMismatchError,
    Chunk,
    DocStore,
    ItemType,
    ParserItem,
    Policy,
    ScoredChunk,
    Span,
    align,
    build_canonical,
    stitch,
)

NO_SNAP = {"snap": "none"}


def make_doc(*texts: str, item_type: ItemType = ItemType.PARAGRAPH) -> CanonicalDocument:
    return build_canonical([ParserItem(t, item_type=item_type) for t in texts])


def chunk_at(doc: CanonicalDocument, doc_id: str, start: int, end: int) -> Chunk:
    return align(doc, [doc.text[start:end]], doc_id=doc_id)[0]


@pytest.fixture
def store(doc: CanonicalDocument) -> DocStore:
    s = DocStore()
    s.put("doc-1", doc)
    return s


def test_overlapping_spans_union_into_one_passage(doc: CanonicalDocument, store: DocStore) -> None:
    hits = [
        (chunk_at(doc, "doc-1", 0, 60), 0.9),
        (chunk_at(doc, "doc-1", 40, 100), 0.8),
    ]
    passages = stitch(hits, store, Policy(**NO_SNAP))
    assert len(passages) == 1
    assert passages[0].span == Span(0, 100)
    assert passages[0].best_score == 0.9
    assert len(passages[0].source_chunk_ids) == 2


def test_adjacent_spans_merge(doc: CanonicalDocument, store: DocStore) -> None:
    hits = [
        (chunk_at(doc, "doc-1", 0, 50), 0.9),
        (chunk_at(doc, "doc-1", 50, 100), 0.8),
    ]
    passages = stitch(hits, store, Policy(**NO_SNAP))
    assert len(passages) == 1
    assert passages[0].span == Span(0, 100)


def test_gap_under_threshold_is_bridged_with_real_text() -> None:
    doc = make_doc(
        "First sentence of the passage.",
        "Middle sentence that was not retrieved.",
        "Final sentence of the passage.",
    )
    store = DocStore()
    store.put("d", doc)
    first = doc.text.index("First")
    final = doc.text.index("Final")
    hits = [
        (chunk_at(doc, "d", first, first + 30), 0.9),
        (chunk_at(doc, "d", final, len(doc.text)), 0.8),
    ]
    passages = stitch(hits, store, Policy(gap=100, **NO_SNAP))
    assert len(passages) == 1
    assert "Middle sentence that was not retrieved." in passages[0].text


def test_gap_over_threshold_is_not_bridged() -> None:
    doc = make_doc(
        "First sentence of the passage.",
        "Middle sentence that was not retrieved.",
        "Final sentence of the passage.",
    )
    store = DocStore()
    store.put("d", doc)
    hits = [
        (chunk_at(doc, "d", 0, 30), 0.9),
        (chunk_at(doc, "d", doc.text.index("Final"), len(doc.text)), 0.8),
    ]
    passages = stitch(hits, store, Policy(gap=5, **NO_SNAP))
    assert len(passages) == 2
    assert "Middle sentence" not in passages[0].text + passages[-1].text


def test_bridged_total_is_capped_per_passage() -> None:
    doc = make_doc("A" * 50, "B" * 40, "C" * 50, "D" * 40, "E" * 50)
    store = DocStore()
    store.put("d", doc)
    spans = [(0, 50), (92, 142), (184, 234)]  # the A, C and E segments
    hits = [(chunk_at(doc, "d", s, e), 0.9) for s, e in spans]
    # Each gap is 42 chars; cap allows one bridge but not two.
    passages = stitch(hits, store, Policy(gap=50, max_bridged_per_passage=50, **NO_SNAP))
    assert len(passages) == 2


def test_bridging_never_crosses_footnote_segments() -> None:
    doc = build_canonical(
        [
            ParserItem("Body before the footnote."),
            ParserItem("A footnote in between.", item_type=ItemType.FOOTNOTE),
            ParserItem("Body after the footnote."),
        ]
    )
    store = DocStore()
    store.put("d", doc)
    after = doc.text.index("Body after")
    hits = [
        (chunk_at(doc, "d", 0, 26), 0.9),
        (chunk_at(doc, "d", after, len(doc.text)), 0.8),
    ]
    passages = stitch(hits, store, Policy(gap=1000, **NO_SNAP))
    assert len(passages) == 2
    assert all("footnote in between" not in p.text for p in passages)


def test_snap_to_sentence_boundaries(doc: CanonicalDocument, store: DocStore) -> None:
    mid = doc.text.index("usage-based")
    hits = [(chunk_at(doc, "doc-1", mid + 2, mid + 7), 0.9)]
    passages = stitch(hits, store, Policy(snap="sentence"))
    assert passages[0].text == "Our pricing is usage-based."


def test_snap_to_paragraph_boundaries(doc: CanonicalDocument, store: DocStore) -> None:
    mid = doc.text.index("usage-based")
    hits = [(chunk_at(doc, "doc-1", mid + 2, mid + 7), 0.9)]
    passages = stitch(hits, store, Policy(snap="paragraph"))
    assert passages[0].text == (
        "Our pricing is usage-based. Enterprise plans include volume discounts."
    )


def test_ordering_position_within_doc_best_score_across_docs() -> None:
    doc_a = make_doc("Alpha one is here.", "Alpha two is here.", "Alpha three is here.")
    doc_b = make_doc("Beta one is here.", "Beta two is here.")
    store = DocStore()
    store.put("a", doc_a)
    store.put("b", doc_b)
    a_three = doc_a.text.index("Alpha three")
    b_one = 0
    hits = [
        (chunk_at(doc_a, "a", a_three, len(doc_a.text)), 0.5),  # late in doc, low score
        (chunk_at(doc_b, "b", b_one, 17), 0.9),  # doc b wins on score
        (chunk_at(doc_a, "a", 0, 18), 0.6),  # early in doc a
    ]
    passages = stitch(hits, store, Policy(gap=0, **NO_SNAP))
    assert [p.doc_id for p in passages] == ["b", "a", "a"]
    assert passages[1].span.start < passages[2].span.start


def test_token_budget_counts_labels_and_drops_low_score_passages_whole(
    doc: CanonicalDocument, store: DocStore
) -> None:
    support = doc.text.index("Support is available")
    hits = [
        (chunk_at(doc, "doc-1", 0, 40), 0.9),
        (chunk_at(doc, "doc-1", support, support + 40), 0.2),
    ]
    full = stitch(hits, store, Policy(**NO_SNAP))
    assert len(full) == 2
    label_cost = len(full[0].render()) - len(full[0].text)
    assert label_cost > 0  # labels are part of the rendered, budgeted text

    # Budget for roughly one passage: the low-score one is dropped whole.
    one_passage_tokens = (len(full[0].render()) + 3) // 4
    trimmed = stitch(hits, store, Policy(budget_tokens=one_passage_tokens + 2, **NO_SNAP))
    assert len(trimmed) == 1
    assert trimmed[0].best_score == 0.9
    assert trimmed[0].text == full[0].text


def test_custom_token_counter_is_used(doc: CanonicalDocument, store: DocStore) -> None:
    hits = [(chunk_at(doc, "doc-1", 0, 40), 0.9)]
    everything_is_huge = stitch(
        hits, store, Policy(budget_tokens=10, token_counter=lambda s: 1_000_000, **NO_SNAP)
    )
    assert everything_is_huge == []


def test_label_template_renders_doc_pages_section(doc: CanonicalDocument, store: DocStore) -> None:
    start = doc.text.index("volume discounts")
    end = doc.text.index("1M tokens") + len("1M tokens")
    hits = [(chunk_at(doc, "doc-1", start, end), 0.9)]
    passages = stitch(hits, store, Policy(**NO_SNAP))
    # Printed labels are available for every touched page, so they are used.
    assert passages[0].label == "[doc-1 · p.2–3 · §1. Pricing]"
    assert passages[0].render().startswith(passages[0].label + "\n")


def test_label_falls_back_to_pdf_indexes_without_printed_labels() -> None:
    doc = build_canonical(
        [
            ParserItem("Text on the first page.", page_index=0),
            ParserItem("Text on the second page.", page_index=1),
        ]
    )
    store = DocStore()
    store.put("d", doc)
    hits = [(chunk_at(doc, "d", 0, len(doc.text)), 0.9)]
    passages = stitch(hits, store, Policy(**NO_SNAP))
    assert "p.0–1" in passages[0].label


def test_discontinuity_marker_between_non_contiguous_passages(
    doc: CanonicalDocument, store: DocStore
) -> None:
    support = doc.text.index("Support is available")
    hits = [
        (chunk_at(doc, "doc-1", 0, 30), 0.9),
        (chunk_at(doc, "doc-1", support, support + 30), 0.8),
    ]
    passages = stitch(hits, store, Policy(gap=0, **NO_SNAP))
    assert len(passages) == 2
    assert passages[0].leading_marker == ""
    assert passages[1].leading_marker == "[...]"
    assert passages[1].render().startswith("[...]\n")


def test_budget_includes_discontinuity_markers(doc: CanonicalDocument, store: DocStore) -> None:
    """Regression (H2H T5): with an exact token counter, the marker's own cost
    overran the budget by a token (801/800) because markers were assigned
    after the budget loop. The budget must hold on the final marked render."""
    support = doc.text.index("Support is available")
    hits = [
        (chunk_at(doc, "doc-1", 0, 30), 0.9),
        (chunk_at(doc, "doc-1", support, support + 30), 0.8),
    ]
    counter = len  # exact character counter: no hidden slack
    both = stitch(
        hits, store, Policy(gap=0, token_counter=counter, budget_tokens=10_000, **NO_SNAP)
    )
    assert len(both) == 2 and both[1].leading_marker == "[...]"
    marked_total = sum(len(p.render()) for p in both)
    unmarked_total = marked_total - len("[...]\n")
    # A budget that fits the passages but not the marker: the low-score
    # passage is dropped whole rather than overflowing.
    tight = stitch(
        hits, store, Policy(gap=0, token_counter=counter, budget_tokens=unmarked_total, **NO_SNAP)
    )
    assert len(tight) == 1
    assert sum(len(p.render()) for p in tight) <= unmarked_total


def test_canonical_hash_mismatch_raises(doc: CanonicalDocument) -> None:
    store = DocStore()
    stale = build_canonical([ParserItem("The document has changed since indexing.")])
    store.put("doc-1", stale)
    hits = [(chunk_at(doc, "doc-1", 0, 20), 0.9)]
    with pytest.raises(CanonicalHashMismatchError):
        stitch(hits, store, Policy(**NO_SNAP))


def test_scored_chunk_and_tuple_inputs_are_equivalent(
    doc: CanonicalDocument, store: DocStore
) -> None:
    chunk = chunk_at(doc, "doc-1", 0, 40)
    via_tuple = stitch([(chunk, 0.9)], store, Policy(**NO_SNAP))
    via_scored = stitch([ScoredChunk(chunk, 0.9)], store, Policy(**NO_SNAP))
    assert via_tuple == via_scored


def test_inline_page_markers() -> None:
    doc = build_canonical(
        [
            ParserItem("Text on the first page.", page_index=0, page_label="1"),
            ParserItem("Text on the second page.", page_index=1, page_label="2"),
        ]
    )
    store = DocStore()
    store.put("d", doc)
    hits = [(chunk_at(doc, "d", 0, len(doc.text)), 0.9)]
    passages = stitch(hits, store, Policy(inline_page_markers=True, **NO_SNAP))
    assert "[p.2] Text on the second page." in passages[0].text


def test_bridge_and_section_helpers_handle_empty_input(doc: CanonicalDocument) -> None:
    from supachunk.stitch import _bridge, _common_section_path

    assert _bridge(doc, [], Policy()) == []
    # A span covering only separator text touches no segment.
    sep_start = doc.text.index("\n\n")
    assert _common_section_path(doc, Span(sep_start, sep_start + 2)) == ()


def test_relative_score_floor_drops_weak_documents(doc: CanonicalDocument, store: DocStore) -> None:
    other = make_doc("Entirely unrelated distractor content lives here.")
    store.put("weak", other)
    hits = [
        (chunk_at(doc, "doc-1", 0, 40), 0.9),
        (chunk_at(other, "weak", 0, 30), 0.3),
    ]
    unfloored = stitch(hits, store, Policy(**NO_SNAP))
    assert {p.doc_id for p in unfloored} == {"doc-1", "weak"}
    floored = stitch(hits, store, Policy(relative_score_floor=0.5, **NO_SNAP))
    assert {p.doc_id for p in floored} == {"doc-1"}


def test_max_passages_per_doc_keeps_best_scored(doc: CanonicalDocument, store: DocStore) -> None:
    support = doc.text.index("Support is available")
    hits = [
        (chunk_at(doc, "doc-1", 0, 30), 0.4),
        (chunk_at(doc, "doc-1", support, support + 30), 0.9),
    ]
    capped = stitch(hits, store, Policy(gap=0, max_passages_per_doc=1, **NO_SNAP))
    assert len(capped) == 1
    assert capped[0].best_score == 0.9


def test_expand_to_budget_fills_unused_budget(doc: CanonicalDocument, store: DocStore) -> None:
    mid = doc.text.index("usage-based")
    hits = [(chunk_at(doc, "doc-1", mid, mid + 10), 0.9)]
    tight = stitch(hits, store, Policy(snap="sentence", budget_tokens=10_000))
    grown = stitch(
        hits, store, Policy(snap="sentence", budget_tokens=10_000, expand_to_budget=True)
    )
    assert len(grown) == 1
    assert len(grown[0].text) > len(tight[0].text)
    # Expansion proceeds by whole paragraphs of canonical text.
    assert grown[0].text in doc.text.replace(doc.text[grown[0].span.end :], "")


def test_expand_to_budget_respects_budget_and_blockers(
    doc: CanonicalDocument, store: DocStore
) -> None:
    mid = doc.text.index("usage-based")
    hits = [(chunk_at(doc, "doc-1", mid, mid + 10), 0.9)]
    policy = Policy(snap="sentence", budget_tokens=40, expand_to_budget=True)
    passages = stitch(hits, store, policy)
    from supachunk.stitch import _default_token_counter

    assert sum(_default_token_counter(p.render()) for p in passages) <= 40
    # The footnote segment is never swallowed by expansion.
    big = stitch(hits, store, Policy(snap="sentence", budget_tokens=10_000, expand_to_budget=True))
    assert "See appendix A." not in big[0].text or "appendix" not in doc.text
