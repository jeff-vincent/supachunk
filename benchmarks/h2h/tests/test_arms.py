"""T5 offline mechanics: arms build/retrieve deterministically with a fake
embedder. Retrieval quality is meaningless here; these tests pin the
machinery — unit creation, budget discipline, assembly shape — without
models. The real dev-fastapi acceptance run is in test_arms_dev_corpus.py
(env-gated)."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence

from h2h.arms import ARMS, make_arm
from h2h.corpora import PreparedCorpusData, PreparedDoc
from h2h.embed import CachedEmbedder
from h2h.packing import enforce_budget
from h2h.tokens import count_tokens
from supachunk import ItemType, ParserItem


def fake_encode(texts: Sequence[str], role: str) -> list[list[float]]:
    """Deterministic unit vectors from text hashes (shared-token geometry:
    texts sharing words land closer because of the bag-of-words component)."""
    out = []
    for text in texts:
        dims = [0.0] * 32
        for word in text.lower().split():
            digest = int(hashlib.sha256(word.encode()).hexdigest(), 16)
            dims[digest % 32] += 1.0
        norm = math.sqrt(sum(d * d for d in dims)) or 1.0
        out.append([d / norm for d in dims])
    return out


PARA_A = (
    "The Alpha valve ships with a stainless manifold. "
    "Its maximum rated flow is 500 liters per minute under standard conditions. "
    "Operators should log the commissioning date."
)
PARA_B = (
    "Maintenance requires isolating the supply line first. "
    "Seal replacement follows the torque table in the appendix. "
    "The torque for the access cover fastener is 41 newton meters."
)
PARA_C = "The Beta pump uses a ceramic impeller rated for slurry service."


def corpus() -> PreparedCorpusData:
    doc_a = PreparedDoc(
        doc_id="doc-a",
        raw_text=PARA_A + "\n\n" + PARA_B,
        items=(
            ParserItem(PARA_A, item_type=ItemType.PARAGRAPH, page_index=0),
            ParserItem(PARA_B, item_type=ItemType.PARAGRAPH, page_index=1),
        ),
        raw_pages=(PARA_A, PARA_B),
    )
    doc_b = PreparedDoc(
        doc_id="doc-b",
        raw_text=PARA_C,
        items=(ParserItem(PARA_C, item_type=ItemType.PARAGRAPH, page_index=0),),
        raw_pages=(PARA_C,),
    )
    return PreparedCorpusData(corpus_id="toy", docs=(doc_a, doc_b))


def built_arm(arm_id: str, params: dict | None = None):
    arm = make_arm(arm_id)
    embedder = CachedEmbedder("fake", fake_encode)
    arm.build(corpus(), embedder, params or {"chunk_tokens": 64, "k": 4})
    return arm


def test_every_arm_builds_and_respects_budget() -> None:
    for arm_id in ARMS:
        arm = built_arm(arm_id)
        for budget in (48, 800):
            result = arm.retrieve("What is the torque for the access cover fastener?", budget)
            tokens = count_tokens(result.context)
            assert tokens <= budget, (arm_id, budget, tokens)
            _, overflowed = enforce_budget(result.context, budget)
            assert overflowed is False, arm_id
            assert result.retrieved, arm_id  # retrieval happened
        # At a generous budget every arm produces passages; at 48 tokens an
        # arm may legitimately produce none (whole-passage admission).
        assert [p.text for p in arm.retrieve("torque access cover", 800).passages], arm_id


def test_retrieve_is_deterministic() -> None:
    for arm_id in ARMS:
        arm = built_arm(arm_id)
        a = arm.retrieve("torque for the access cover", 200)
        b = arm.retrieve("torque for the access cover", 200)
        assert a.context == b.context, arm_id


def test_naive_returns_chunks_in_score_order() -> None:
    arm = built_arm("naive")
    result = arm.retrieve("ceramic impeller slurry", 800)
    scores = [u.score for u in result.retrieved]
    assert scores == sorted(scores, reverse=True)
    assert result.passages[0].text == result.retrieved[0].text  # rank preserved


def test_neighbor_merges_adjacent_hits_without_duplication() -> None:
    arm = built_arm("neighbor", {"chunk_tokens": 32, "k": 6})
    result = arm.retrieve("torque table for seal replacement on the supply line", 800)
    # Adjacent hits in one doc merge into one passage: no text appears twice.
    for passage in result.passages:
        assert result.context.count(passage.text) == 1


def test_supachunk_arm_stitches_with_labels_and_pages() -> None:
    arm = built_arm("sc")
    result = arm.retrieve("What is the torque for the access cover fastener?", 800)
    assert any(p.text.startswith("[doc-") for p in result.passages)  # labels render
    hit_pages = [p.pages for p in result.passages if p.pages is not None]
    assert hit_pages, "supachunk passages carry zero-indexed pages"
    assert all(0 in pages or 1 in pages for pages in hit_pages)
    # Spans are the locators.
    assert all(isinstance(u.locator, tuple) for u in result.retrieved)


def test_sc_sent_embeds_sentences() -> None:
    sc = built_arm("sc")
    sent = built_arm("sc-sent")
    assert len(sent._units) > len(sc._units)  # finer units
    # Sentence units are single sentences.
    assert all(u.text.count(". ") == 0 for u in sent._units)


def test_sc_expand_fills_more_budget_than_sc() -> None:
    sc = built_arm("sc")
    expand = built_arm("sc+expand", {"chunk_tokens": 64, "k": 4, "expand_to_budget": True})
    query = "What is the torque for the access cover fastener?"
    t_sc = count_tokens(sc.retrieve(query, 160).context)
    t_ex = count_tokens(expand.retrieve(query, 160).context)
    assert t_ex >= t_sc
