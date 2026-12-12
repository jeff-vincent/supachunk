"""T4 acceptance: BudgetPacker and metrics M1-M7/M9 golden cases (offline)."""

from __future__ import annotations

import pytest

from h2h.gold import Evidence, GoldItem
from h2h.metrics import score_query, soft_coverage, tokens_per_correct
from h2h.packing import BudgetPacker, enforce_budget
from h2h.tokens import count_tokens
from h2h.types import ArmResult, Passage, RetrievedUnit

SENT = "The quick brown fox jumps over the lazy dog. "  # ~10 tokens


def item(**overrides: object) -> GoldItem:
    base = GoldItem(
        id="g-1",
        corpus="test-prose-a",
        doc_id="doc-a",
        query="What is the configured retry limit?",
        answer="3",
        evidence=[Evidence(doc_id="doc-a", text="The retry limit defaults to 3 attempts.")],
        split="test",
        reviewed=True,
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


def result(
    context: str,
    passages: list[Passage] | None = None,
    retrieved: list[RetrievedUnit] | None = None,
) -> ArmResult:
    return ArmResult(
        context=context,
        passages=passages if passages is not None else [Passage(context, "doc-a")],
        retrieved=retrieved or [],
        timings={},
    )


# --- packer ---


def long_passage(n: int, tag: str) -> Passage:
    return Passage((SENT * n) + f"Unique marker {tag}.", "doc-a")


def test_whole_packer_skips_oversize_and_keeps_later_fit() -> None:
    packer = BudgetPacker("whole")
    big = long_passage(40, "big")  # ~400 tokens
    small = long_passage(2, "small")
    packed = packer.pack([big, small], budget_tokens=60)
    assert packed.skipped == 1
    assert packed.passages == [small]
    assert packed.tokens == count_tokens(packed.context) <= 60
    assert "marker small" in packed.context


def test_truncate_packer_cuts_at_sentence_boundary_and_stops() -> None:
    packer = BudgetPacker("truncate")
    big = long_passage(40, "big")
    after = long_passage(1, "after")
    packed = packer.pack([big, after], budget_tokens=55)
    assert packed.truncated is True
    assert packed.passages[0].text.endswith("dog.")  # cut on a sentence end
    assert count_tokens(packed.context) <= 55
    assert "after" not in packed.context  # truncated passage is final
    # Metadata survives truncation.
    paged = Passage((SENT * 40) + "End.", "doc-a", pages=(3,))
    packed = packer.pack([paged], budget_tokens=55)
    assert packed.passages[0].pages == (3,)


def test_truncate_packer_skips_when_no_sentence_fits() -> None:
    packer = BudgetPacker("truncate")
    unbreakable = Passage("word " * 300, "doc-a")  # no sentence boundary at all
    small = long_passage(1, "small")
    packed = packer.pack([unbreakable, small], budget_tokens=30)
    assert packed.truncated is False and packed.skipped == 1
    assert packed.passages == [small]


def test_doc_header_counts_against_budget() -> None:
    passage = Passage(SENT * 3, "docs/configuration-guide")
    bare = BudgetPacker("whole", header="none").pack([passage], 40)
    headed = BudgetPacker("whole", header="doc").pack([passage], 40)
    assert headed.context.startswith("[docs/configuration-guide]\n")
    assert headed.tokens > bare.tokens
    # The same budget can therefore stop fitting once the header is on.
    tight = bare.tokens  # exactly the bare size
    assert BudgetPacker("whole", header="doc").pack([passage], tight).passages == []


def test_enforce_budget_cuts_and_flags_overflow() -> None:
    text = SENT * 30
    cut, overflowed = enforce_budget(text, 50)
    assert overflowed is True
    assert count_tokens(cut) == 50
    ok, flagged = enforce_budget("short", 50)
    assert ok == "short" and flagged is False


# --- metrics ---


def test_m1_strict_containment_folds_encodings() -> None:
    # pypdf-style ligature and hyphen wrap must not break containment.
    score = score_query(
        item(evidence=[Evidence("doc-a", "the financial lifecycle costs")]),
        result("… the ﬁnancial life-\ncycle costs …"),
    )
    assert score.strict is True
    # Markdown inline markup is formatting: Docling re-serialization drops
    # backticks/emphasis, so neither side may hinge on them.
    score = score_query(
        item(evidence=[Evidence("doc-a", "use `await` inside **async** functions")]),
        result("use await inside async functions"),
    )
    assert score.strict is True


def test_m2_soft_hits_when_linearization_reorders_tokens() -> None:
    evidence = "Revenue 4521 Cost 1200 Margin 3321"
    context = "Margin 3321\nRevenue 4521\nCost 1200"  # table flattened differently
    score = score_query(item(evidence=[Evidence("doc-a", evidence)]), result(context))
    assert score.strict is False and score.soft is True


def test_m2_requires_single_passage() -> None:
    evidence = "alpha beta gamma delta epsilon"
    split_passages = [Passage("alpha beta", "doc-a"), Passage("gamma delta epsilon", "doc-a")]
    score = score_query(
        item(evidence=[Evidence("doc-a", evidence)]),
        result("alpha beta\n\ngamma delta epsilon", passages=split_passages),
    )
    assert score.soft is False  # scattered across passages does not count


def test_straddle_attribution_retrieved_vs_assembly_vs_retrieval_miss() -> None:
    evidence = Evidence("doc-a", "limit defaults to 3 attempts for idempotent calls")
    # Straddles two adjacent retrieved chunks -> retrieved; absent from context -> assembly loss.
    units = [
        RetrievedUnit("doc-a", "The retry limit defaults to 3", (100, 129), 0.9),
        RetrievedUnit("doc-a", "attempts for idempotent calls only.", (130, 165), 0.8),
    ]
    score = score_query(item(evidence=[evidence]), result("unrelated context", retrieved=units))
    assert score.assembly_loss is True and score.retrieval_miss is False


def test_cross_document_units_never_join_for_the_straddle_rule() -> None:
    # The halves live in different documents: joining them would fabricate
    # a retrieval hit, so the rule joins per-document groups only.
    evidence = Evidence("doc-a", "limit defaults to 3 attempts for idempotent calls")
    units = [
        RetrievedUnit("doc-a", "The retry limit defaults to 3", (100, 129), 0.9),
        RetrievedUnit("doc-b", "attempts for idempotent calls only.", (130, 165), 0.8),
    ]
    score = score_query(item(evidence=[evidence]), result("unrelated", retrieved=units))
    assert score.retrieval_miss is True


def test_text_match_counts_regardless_of_source_document() -> None:
    # Containment (M1) is text-level wherever the text came from, so the
    # retrieval rule is too: a whole-evidence match in another document's
    # unit counts as retrieved (boilerplate exists in several places).
    evidence = Evidence("doc-a", "limit defaults to 3 attempts")
    units = [RetrievedUnit("doc-b", "The limit defaults to 3 attempts.", 0, 0.9)]
    score = score_query(item(evidence=[evidence]), result("unrelated", retrieved=units))
    assert score.retrieval_miss is False


def test_non_adjacent_units_never_join_for_the_straddle_rule() -> None:
    # Review fix: units from distant regions of one document must not be
    # concatenated into a fabricated match.
    evidence = Evidence("doc-a", "limit defaults to 3 attempts for idempotent calls")
    far_apart = [
        RetrievedUnit("doc-a", "The retry limit defaults to 3", (100, 129), 0.9),
        RetrievedUnit("doc-a", "attempts for idempotent calls only.", (5000, 5035), 0.8),
    ]
    score = score_query(item(evidence=[evidence]), result("unrelated", retrieved=far_apart))
    assert score.retrieval_miss is True
    # Sequence locators: consecutive join, gapped do not.
    consecutive = [
        RetrievedUnit("doc-a", "The retry limit defaults to 3", 4, 0.9),
        RetrievedUnit("doc-a", "attempts for idempotent calls only.", 5, 0.8),
    ]
    gapped = [
        RetrievedUnit("doc-a", "The retry limit defaults to 3", 4, 0.9),
        RetrievedUnit("doc-a", "attempts for idempotent calls only.", 9, 0.8),
    ]
    assert (
        score_query(item(evidence=[evidence]), result("x", retrieved=consecutive)).retrieval_miss
        is False
    )
    assert (
        score_query(item(evidence=[evidence]), result("x", retrieved=gapped)).retrieval_miss is True
    )


def test_retrieval_miss_when_evidence_never_retrieved() -> None:
    units = [RetrievedUnit("doc-a", "something unrelated entirely", (0, 20), 0.9)]
    score = score_query(item(), result("also unrelated", retrieved=units))
    assert score.retrieval_miss is True and score.assembly_loss is False


def test_any_of_and_multi_evidence_rules() -> None:
    two = [
        Evidence("doc-a", "The retry limit defaults to 3 attempts."),
        Evidence("doc-a", "Retries use exponential backoff."),
    ]
    context = "The retry limit defaults to 3 attempts. Nothing else."
    strict_all = score_query(item(evidence=two), result(context))
    assert strict_all.strict is False and strict_all.strict_lenient is True
    any_of = score_query(item(evidence=two, any_of=True), result(context))
    assert any_of.strict is True


def test_m6_distractor_exposure_is_word_bounded() -> None:
    score = score_query(
        item(distractor_values=["7,200 rpm"], strata=["distractor"]),
        result("The other unit runs at 7,200 rpm. The retry limit defaults to 3 attempts."),
    )
    assert score.distractor_exposed is True
    # Review fix: '30' must not match inside '300'.
    score = score_query(
        item(distractor_values=["30"], strata=["distractor"]),
        result("The reading was 300 units yesterday."),
    )
    assert score.distractor_exposed is False
    score = score_query(
        item(distractor_values=["30"], strata=["distractor"]),
        result("The reading was 30 units yesterday."),
    )
    assert score.distractor_exposed is True


def test_m7_page_attribution_and_na() -> None:
    evidence = [Evidence("doc-a", "The retry limit defaults to 3 attempts.", page=4)]
    right = Passage("The retry limit defaults to 3 attempts.", "doc-a", pages=(4,))
    wrong = Passage("The retry limit defaults to 3 attempts.", "doc-a", pages=(9,))
    wide = Passage("The retry limit defaults to 3 attempts.", "doc-a", pages=(1, 2, 3, 4, 5))
    assert score_query(
        item(evidence=evidence), result("ctx", passages=[right])
    ).page_attribution == (
        1,
        1,
        1,
    )
    assert score_query(
        item(evidence=evidence), result("ctx", passages=[right, wrong])
    ).page_attribution == (1, 2, 2)
    # Wide page ranges make attribution cheap: the page total exposes it.
    assert score_query(
        item(evidence=evidence), result("ctx", passages=[wide])
    ).page_attribution == (
        1,
        1,
        5,
    )
    # Arms without page metadata are N/A, not zero.
    unpaged = Passage("The retry limit defaults to 3 attempts.", "doc-a")
    assert (
        score_query(item(evidence=evidence), result("ctx", passages=[unpaged])).page_attribution
        is None
    )


def test_m3_tokens_and_m9() -> None:
    score = score_query(item(), result("four words of context"))
    assert score.tokens == count_tokens("four words of context")
    assert tokens_per_correct(1000, 4) == 250.0
    assert tokens_per_correct(1000, 0) is None


def test_soft_coverage_threshold_edge() -> None:
    # 4 of 5 tokens = exactly 0.8: counts as soft containment.
    score = soft_coverage("one two three four five", "one two three four")
    assert score == pytest.approx(0.8)
