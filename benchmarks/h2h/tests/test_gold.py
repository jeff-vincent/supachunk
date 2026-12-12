"""T3 acceptance: gold validators, strata tagger, sealing, drafting, review.

Offline: the LLM is faked, token counts come from the cached cl100k_base.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from h2h.gold import (
    Evidence,
    GoldItem,
    duplicate_evidence_ids,
    load_gold,
    save_gold,
    seal_gold,
    validate_item,
    verify_sealed,
)
from h2h.gold_draft import draft_items, parse_draft_response
from h2h.gold_review import review
from h2h.llm import CachedLLM, LLMCallCapExceeded
from h2h.strata import tag_strata
from h2h.tokens import count_tokens

DOC = (
    "The scheduler assigns pods to nodes based on resource requests. "
    "Each scheduling cycle scores feasible nodes and binds the pod to the winner."
)
DOCS = {"concepts/scheduler": DOC}


def valid_item(**overrides: object) -> GoldItem:
    base = GoldItem(
        id="t-1",
        corpus="test-prose-a",
        doc_id="concepts/scheduler",
        query="What does the scheduler use to pick a node for a pod?",
        answer="Resource requests and node scores",
        evidence=[
            Evidence(
                doc_id="concepts/scheduler",
                text="Each scheduling cycle scores feasible nodes and binds the pod to the winner.",
            )
        ],
        split="test",
        reviewed=True,
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


# --- validators ---


def test_valid_item_passes() -> None:
    assert validate_item(valid_item(), DOCS, require_reviewed=True) == []


def test_evidence_must_be_verbatim_folded() -> None:
    item = valid_item(evidence=[Evidence("concepts/scheduler", "text that is not in the doc")])
    assert any("not found verbatim" in e for e in validate_item(item, DOCS))
    # Folding tolerates encoding differences, not wording changes.
    ligature = valid_item(
        evidence=[Evidence("concepts/scheduler", "scores feasible nodes and binds the pod")]
    )
    assert validate_item(ligature, DOCS) == []


def test_query_evidence_six_gram_leakage_rejected() -> None:
    item = valid_item(query="When does each scheduling cycle scores feasible nodes happen?")
    assert any("6-gram" in e for e in validate_item(item, DOCS))


def test_answer_word_limit() -> None:
    item = valid_item(answer=" ".join(["word"] * 26))
    assert any("longer than 25" in e for e in validate_item(item, DOCS))


def test_unknown_doc_and_unreviewed_test_item() -> None:
    item = valid_item(doc_id="nowhere", evidence=[Evidence("nowhere", "x")], reviewed=False)
    errors = validate_item(item, DOCS, require_reviewed=True)
    assert any("unknown doc_id" in e for e in errors)
    assert any("reviewed" in e for e in errors)


def test_duplicate_evidence_flagged_for_any_of() -> None:
    docs = {"a": "The retry limit is 3. Some filler. The retry limit is 3.", "b": "unrelated"}
    item = valid_item(id="dup-1", evidence=[Evidence("a", "The retry limit is 3.")], doc_id="a")
    assert duplicate_evidence_ids([item], docs) == ["dup-1"]
    item.any_of = True
    assert duplicate_evidence_ids([item], docs) == []


# --- strata (real token counts, A3) ---


def test_single_vs_straddle_uses_real_reference_chunks() -> None:
    sentence = "The quick brown fox jumps over the lazy dog. "
    filler = sentence * 60  # well past one 256-token chunk
    evidence_inside = "A target fact sits here wholly inside the first chunk."
    doc_single = evidence_inside + " " + filler
    assert tag_strata(evidence_inside, doc_single) == ["single"]

    # Grow the prefix until the first 256-token boundary falls inside the evidence.
    evidence = "This evidence sentence crosses the reference chunk boundary by construction."
    prefix = ""
    while count_tokens(prefix + evidence) <= 256:
        prefix += sentence
    doc_straddle = prefix + evidence + " " + filler
    assert count_tokens(prefix) < 256 < count_tokens(prefix + evidence)
    assert tag_strata(evidence, doc_straddle) == ["straddle"]


def test_page_break_and_distractor_tags() -> None:
    tags = tag_strata("evidence text", "evidence text", evidence_pages=[3, 4])
    assert "straddle" in tags and "page-break" in tags
    assert "distractor" in tag_strata("x", "x", distractor_values=["42"])


def test_multi_paragraph_tag() -> None:
    evidence = "First paragraph end.\n\nSecond paragraph start."
    doc = "Intro.\n\n" + evidence + "\n\nOutro."
    assert "multi-paragraph" in tag_strata(evidence, doc)


def test_evidence_spanning_line_wraps_is_still_located() -> None:
    # Candidate sentences have collapsed whitespace; source text wraps lines.
    doc = "Filler intro text.\nThe scheduler assigns pods\nto nodes based on\nrequests. More."
    evidence = "The scheduler assigns pods to nodes based on requests."
    assert tag_strata(evidence, doc) == ["single"]
    # Multi-paragraph detection reads the located source region.
    doc2 = "A first part of the sentence\n\ncontinues after a paragraph break."
    evidence2 = "A first part of the sentence continues after a paragraph break."
    assert "multi-paragraph" in tag_strata(evidence2, doc2)


# --- sealing ---


def test_seal_and_verify_detect_mutation(tmp_path: Path) -> None:
    gold = tmp_path / "gold"
    gold.mkdir()
    save_gold(gold / "test-prose-a.jsonl", [valid_item()])
    seal_gold(gold)
    assert verify_sealed(gold) == []
    save_gold(gold / "test-prose-a.jsonl", [valid_item(answer="tampered")])
    assert any("hash mismatch" in p for p in verify_sealed(gold))
    (gold / "test-prose-a.jsonl").unlink()
    assert any("missing" in p for p in verify_sealed(gold))


# --- llm cache and cap ---


def test_llm_cache_second_call_is_free(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake(model: str, prompt: str) -> str:
        calls.append(prompt)
        return "out"

    llm = CachedLLM(fake, cache_path=tmp_path / "cache.sqlite")
    assert llm.complete("draft", "m", "p1") == "out"
    assert llm.complete("draft", "m", "p1") == "out"
    assert len(calls) == 1 and llm.cache_hits == 1
    # persists across instances
    llm2 = CachedLLM(fake, cache_path=tmp_path / "cache.sqlite")
    assert llm2.complete("draft", "m", "p1") == "out"
    assert len(calls) == 1


def test_llm_call_cap_aborts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("H2H_MAX_LLM_CALLS", "1")
    llm = CachedLLM(lambda m, p: "out")
    llm.complete("draft", "m", "p1")
    with pytest.raises(LLMCallCapExceeded):
        llm.complete("draft", "m", "p2")
    llm.complete("draft", "m", "p1")  # cached: always allowed


# --- drafting with a fake LLM ---

CANDIDATE = {
    "corpus": "test-prose-a",
    "doc_id": "concepts/scheduler",
    "evidence": "Each scheduling cycle scores feasible nodes and binds the pod to the winner.",
    "context_prev": "The scheduler assigns pods to nodes based on resource requests.",
    "context_next": "",
    "strata": ["single"],
    "distractor_value_hints": [],
    "id": "abc123",
}


def test_draft_items_validates_and_tags(tmp_path: Path) -> None:
    def fake(model: str, prompt: str) -> str:
        assert "EVIDENCE: Each scheduling cycle" in prompt
        return json.dumps(
            {"query": "How does scheduling pick a node?", "answer": "Highest-scoring feasible node"}
        )

    drafts, rejects = draft_items([CANDIDATE], CachedLLM(fake), "m", DOCS)
    assert rejects == []
    (item,) = drafts
    assert item.id == "test-prose-a-abc123"
    assert item.reviewed is False and item.author == "llm+human"
    assert item.strata == ["single"]
    assert item.evidence[0].text == CANDIDATE["evidence"]  # verbatim, never rewritten


def test_draft_rejects_leaky_or_unparseable() -> None:
    def always_leaky(model: str, prompt: str) -> str:
        return json.dumps(
            {
                "query": "When does each scheduling cycle scores feasible nodes run?",
                "answer": "x",
            }
        )

    drafts, rejects = draft_items([CANDIDATE], CachedLLM(always_leaky), "m", DOCS)
    assert drafts == [] and "6-gram" in rejects[0]["reason"]

    drafts, rejects = draft_items(
        [CANDIDATE], CachedLLM(lambda m, p: "not json"), "m", DOCS, max_repairs=0
    )
    assert drafts == [] and "unparseable" in rejects[0]["reason"]


def test_draft_repair_retry_fixes_leaky_query() -> None:
    def leaky_then_clean(model: str, prompt: str) -> str:
        if "rejected" in prompt:  # the repair prompt names the violation
            assert "6-gram" in prompt
            return json.dumps(
                {"query": "How does node selection conclude?", "answer": "Highest score wins"}
            )
        return json.dumps(
            {
                "query": "When does each scheduling cycle scores feasible nodes run?",
                "answer": "x",
            }
        )

    llm = CachedLLM(leaky_then_clean)
    drafts, rejects = draft_items([CANDIDATE], llm, "m", DOCS)
    assert rejects == [] and len(drafts) == 1
    assert drafts[0].query == "How does node selection conclude?"
    assert llm.calls_made == 2  # one repair round


def test_draft_does_not_retry_unrepairable_evidence_failures() -> None:
    bad_candidate = dict(CANDIDATE, evidence="text that is not in the source document")

    calls = []

    def count(model: str, prompt: str) -> str:
        calls.append(prompt)
        return json.dumps({"query": "A clean unrelated question?", "answer": "yes"})

    drafts, rejects = draft_items([bad_candidate], CachedLLM(count), "m", DOCS)
    assert drafts == [] and "not found verbatim" in rejects[0]["reason"]
    assert len(calls) == 1  # rephrasing cannot fix missing evidence


def test_parse_draft_response_tolerates_wrapping() -> None:
    assert parse_draft_response('Sure!\n{"query": "q", "answer": "a"}\n') == ("q", "a")
    with pytest.raises(ValueError):
        parse_draft_response("no json here")


# --- review CLI: resumable ---


def test_review_is_resumable(tmp_path: Path) -> None:
    import io

    drafts_path = tmp_path / "x.draft.jsonl"
    decisions = tmp_path / "x.draft.decisions.jsonl"
    items = [valid_item(id=f"t-{i}", reviewed=False) for i in range(3)]
    save_gold(drafts_path, items)

    # Session 1: accept t-0, then quit.
    out = io.StringIO()
    accepted = review(load_gold(drafts_path), decisions, stdin=io.StringIO("a\nq\n"), stdout=out)
    assert [i.id for i in accepted] == ["t-0"]
    assert accepted[0].reviewed is True

    # Session 2 resumes at t-1: edit it, reject t-2.
    accepted = review(
        load_gold(drafts_path),
        decisions,
        stdin=io.StringIO("e\nBetter query?\n\nr\n"),
        stdout=io.StringIO(),
    )
    assert [i.id for i in accepted] == ["t-0", "t-1"]
    assert accepted[1].query == "Better query?"
    assert accepted[1].answer == items[1].answer  # blank edit keeps the draft value

    # Session 3: nothing pending, decisions stand.
    out = io.StringIO()
    accepted = review(load_gold(drafts_path), decisions, stdin=io.StringIO(""), stdout=out)
    assert "0 to go" in out.getvalue()
    assert [i.id for i in accepted] == ["t-0", "t-1"]
