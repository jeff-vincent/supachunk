"""Query-level metrics M1-M7 and M9 (SPEC section 5). Arm-agnostic by rule.

Multi-evidence scoring follows A2: every metric is computed per evidence
item; the query level reports a strict rule (all items) and a lenient rule
(any item). ``any_of: true`` means one evidence entry satisfies the query by
definition, so the strict query rule collapses to lenient.

Miss attribution (M4/M5) uses the straddle-aware rule: evidence counts as
*retrieved* when the folded join of the arm's retrieved units for a document
(in locator order) contains the folded evidence — so evidence straddling two
retrieved, adjacent units is a retrieval hit, and losing it from the final
context is an assembly loss, not a retrieval miss.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from h2h.corpora import bench_module
from h2h.gold import Evidence, GoldItem
from h2h.tokens import count_tokens
from h2h.types import ArmResult, Passage, RetrievedUnit

SOFT_COVERAGE_THRESHOLD = 0.8

_ALNUM = re.compile(r"[0-9A-Za-z]+")


@lru_cache(maxsize=1)
def _fold() -> Callable[[str], str]:
    fold: Callable[[str], str] = bench_module("scoring").fold
    return fold


def alnum_tokens(text: str) -> list[str]:
    return [t.lower() for t in _ALNUM.findall(text)]


def soft_coverage(evidence_text: str, context_text: str) -> float:
    """Share of the evidence's alphanumeric tokens present in the context
    (multiset: repeated evidence tokens need matching multiplicity)."""
    needed = Counter(alnum_tokens(evidence_text))
    if not needed:
        return 1.0
    have = Counter(alnum_tokens(context_text))
    missing = sum((needed - have).values())
    return 1.0 - missing / sum(needed.values())


@dataclass
class EvidenceScore:
    strict: bool  # M1: folded evidence appears in the final context
    soft: bool  # M2: coverage >= 0.8 within a single passage
    retrieved: bool  # straddle-aware: units for the doc, joined, contain it
    assembly_loss: bool  # M4: retrieved but not strictly contained
    retrieval_miss: bool  # M5: never retrieved (and not contained)


@dataclass
class QueryScore:
    evidence: list[EvidenceScore]
    strict: bool  # query-level M1 under the item's rule (any_of -> any, else all)
    strict_lenient: bool  # any evidence contained
    soft: bool  # query-level M2 under the item's rule
    tokens: int  # M3
    assembly_loss: bool  # any evidence lost at assembly
    retrieval_miss: bool  # any evidence never retrieved
    distractor_exposed: bool  # M6; meaningful on the distractor stratum
    page_attribution: tuple[int, int] | None  # M7 (hits, scored); None = N/A


def evidence_retrieved(evidence: Evidence, retrieved: Sequence[RetrievedUnit]) -> bool:
    fold = _fold()
    needle = fold(evidence.text)
    by_doc: dict[str, list[RetrievedUnit]] = {}
    for unit in retrieved:
        by_doc.setdefault(unit.doc_id, []).append(unit)
    for units in by_doc.values():
        ordered = sorted(units, key=_locator_key)
        joined = fold(" ".join(unit.text for unit in ordered))
        if needle in joined:
            return True
    return False


def _locator_key(unit: RetrievedUnit) -> tuple[int, int]:
    if isinstance(unit.locator, tuple):
        return (unit.locator[0], unit.locator[1])
    return (unit.locator, unit.locator)


def _page_attribution(item: GoldItem, passages: Sequence[Passage]) -> tuple[int, int] | None:
    """M7: among passages satisfying M2 for an evidence item with a gold page,
    the fraction whose reported pages include that page. N/A (None) when no
    passage carries page metadata."""
    if not any(p.pages is not None for p in passages):
        return None
    hits = scored = 0
    for evidence in item.evidence:
        if evidence.page is None:
            continue
        for passage in passages:
            if soft_coverage(evidence.text, passage.text) < SOFT_COVERAGE_THRESHOLD:
                continue
            scored += 1
            if passage.pages is not None and evidence.page in passage.pages:
                hits += 1
    if scored == 0:
        return None
    return hits, scored


def score_query(item: GoldItem, result: ArmResult) -> QueryScore:
    fold = _fold()
    folded_context = fold(result.context)

    evidence_scores: list[EvidenceScore] = []
    for evidence in item.evidence:
        strict = fold(evidence.text) in folded_context
        soft = any(
            soft_coverage(evidence.text, passage.text) >= SOFT_COVERAGE_THRESHOLD
            for passage in result.passages
        )
        retrieved = strict or evidence_retrieved(evidence, result.retrieved)
        evidence_scores.append(
            EvidenceScore(
                strict=strict,
                soft=soft,
                retrieved=retrieved,
                assembly_loss=retrieved and not strict,
                retrieval_miss=not retrieved,
            )
        )

    aggregate = any if item.any_of else all
    distractor = any(fold(value) in folded_context for value in item.distractor_values)
    return QueryScore(
        evidence=evidence_scores,
        strict=aggregate(e.strict for e in evidence_scores),
        strict_lenient=any(e.strict for e in evidence_scores),
        soft=aggregate(e.soft for e in evidence_scores),
        tokens=count_tokens(result.context),
        assembly_loss=any(e.assembly_loss for e in evidence_scores),
        retrieval_miss=any(e.retrieval_miss for e in evidence_scores),
        distractor_exposed=distractor,
        page_attribution=_page_attribution(item, result.passages),
    )


def tokens_per_correct(total_tokens: int, correct: int) -> float | None:
    """M9; None when nothing was correct (reported as such, never as 0)."""
    if correct == 0:
        return None
    return total_tokens / correct
