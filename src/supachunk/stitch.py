"""Query-time stitching: retrieved chunks -> clean, ordered, budgeted passages.

Spec section 7 (P0, "stitch()"):

1. Group hits by ``(doc_id, canonical_hash)`` and union spans.
2. Bridge gaps under a threshold, capped per passage, never across footnote or
   page header/footer segments.
3. Snap outward to sentence or paragraph boundaries.
4. Order passages by position within a document and by best score across documents.
5. Enforce a token budget (labels included) by dropping whole passages from the
   low-score end.
6. Emit each passage with a label from a configurable template, with optional
   inline page markers at page breaks and a configurable marker between
   non-contiguous passages of one document.

A ``canonical_hash`` mismatch on resolve raises
:class:`supachunk.errors.CanonicalHashMismatchError`.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal

from supachunk.canonical import BRIDGE_BLOCKING_ITEM_TYPES, CanonicalDocument
from supachunk.chunk import Chunk
from supachunk.errors import CanonicalHashMismatchError
from supachunk.spans import Span

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from supachunk.store.base import DocStoreProtocol

__all__ = ["DEFAULT_LABEL_TEMPLATE", "Passage", "Policy", "ScoredChunk", "stitch"]

#: Default label template; ``pages`` are printed page labels when every touched
#: segment carries one, PDF page indexes otherwise.
DEFAULT_LABEL_TEMPLATE = "[{doc} · p.{pages} · §{section}]"


def _default_token_counter(text: str) -> int:
    """Tokenizer-agnostic estimate: roughly four characters per token, plus a
    two-token reserve so budgets hold after passages are joined with
    separators (e.g. ``"\\n\\n"``) into one context string."""
    return max(1, (len(text) + 3) // 4) + 2


@dataclass(frozen=True, slots=True)
class ScoredChunk:
    """A retrieved chunk paired with its retrieval score."""

    chunk: Chunk
    score: float


@dataclass(frozen=True, slots=True)
class Policy:
    """Stitching policy (spec section 8)."""

    gap: int = 200  # max characters bridged between spans
    max_bridged_per_passage: int = 1000  # cap on total bridged characters
    snap: Literal["sentence", "paragraph", "none"] = "sentence"
    budget_tokens: int = 2000
    label: str = DEFAULT_LABEL_TEMPLATE
    inline_page_markers: bool = False
    discontinuity_marker: str = "[...]"
    # Passage admission (benchmark-driven): healing completes sentences for
    # wrong-document hits too, surfacing distractor values. These knobs trade
    # recall for attribution precision.
    relative_score_floor: float | None = None  # drop hits < floor * best hit score
    max_passages_per_doc: int | None = None  # keep top-N passages per document
    # Budget utilization (benchmark-driven): when the surviving passages
    # leave budget unused, grow them outward paragraph by paragraph (best
    # score first, never across footnotes/furniture) until the budget is
    # spent or nothing can grow.
    expand_to_budget: bool = False
    # Budget counting is tokenizer-agnostic by default; embed-model profiles
    # (v0.2) supply real tokenizers.
    token_counter: Callable[[str], int] | None = None


@dataclass(frozen=True, slots=True)
class Passage:
    """A stitched slice of canonical text from one document."""

    doc_id: str
    canonical_hash: str
    span: Span
    text: str
    label: str
    pages: tuple[int, ...]
    section_path: tuple[str, ...]
    best_score: float
    source_chunk_ids: tuple[str, ...]
    leading_marker: str = field(default="", compare=False)

    def render(self) -> str:
        """Label plus text, ready to join into the LLM context."""
        parts = []
        if self.leading_marker:
            parts.append(self.leading_marker)
        parts.append(self.label)
        parts.append(self.text)
        return "\n".join(parts)


def _merge_touching(spans: list[Span]) -> list[Span]:
    merged: list[Span] = []
    for span in sorted(spans):
        if merged and merged[-1].touches(span):
            merged[-1] = merged[-1].union(span)
        else:
            merged.append(span)
    return merged


def _gap_is_blocked(doc: CanonicalDocument, gap: Span) -> bool:
    return any(seg.item_type in BRIDGE_BLOCKING_ITEM_TYPES for seg in doc.segments.segments_in(gap))


def _bridge(doc: CanonicalDocument, spans: list[Span], policy: Policy) -> list[Span]:
    """Merge spans whose gaps are small, within budget, and unblocked."""
    if not spans:
        return []
    out = [spans[0]]
    bridged = 0
    for span in spans[1:]:
        gap = out[-1].gap_to(span)
        gap_region = Span(out[-1].end, span.start)
        if (
            gap <= policy.gap
            and bridged + gap <= policy.max_bridged_per_passage
            and not _gap_is_blocked(doc, gap_region)
        ):
            out[-1] = Span(out[-1].start, span.end)
            bridged += gap
        else:
            out.append(span)
            bridged = 0
    return out


def _snap(doc: CanonicalDocument, span: Span, policy: Policy) -> Span:
    index = doc.boundary_index
    if index is None or policy.snap == "none":
        return span
    if policy.snap == "paragraph":
        return index.snap_to_paragraph(span)
    return index.snap_to_sentence(span)


def _pages_string(doc: CanonicalDocument, span: Span) -> str:
    """Printed labels when every touched page has one; PDF indexes otherwise."""
    segments = [s for s in doc.segments.segments_in(span) if s.page_index is not None]
    if not segments:
        return "?"
    labels: list[str] = []
    indexes: list[int] = []
    all_labelled = True
    for seg in segments:
        if seg.page_index is not None and seg.page_index not in indexes:
            indexes.append(seg.page_index)
            labels.append(seg.page_label if seg.page_label is not None else "")
            if seg.page_label is None:
                all_labelled = False
    rendered = labels if all_labelled else [str(i) for i in indexes]
    if len(rendered) == 1:
        return rendered[0]
    return f"{rendered[0]}\u2013{rendered[-1]}"


def _common_section_path(doc: CanonicalDocument, span: Span) -> tuple[str, ...]:
    paths = [seg.section_path for seg in doc.segments.segments_in(span)]
    if not paths:
        return ()
    prefix = list(paths[0])
    for path in paths[1:]:
        length = 0
        for a, b in zip(prefix, path, strict=False):
            if a != b:
                break
            length += 1
        prefix = prefix[:length]
    return tuple(prefix)


def _passage_text(doc: CanonicalDocument, span: Span, policy: Policy) -> str:
    if not policy.inline_page_markers:
        return span.slice(doc.text)
    pieces: list[str] = []
    cursor = span.start
    previous_page: int | None = None
    for seg in doc.segments.segments_in(span):
        if (
            previous_page is not None
            and seg.page_index is not None
            and seg.page_index != previous_page
            and seg.span.start > span.start
        ):
            pieces.append(doc.text[cursor : seg.span.start])
            marker_page = seg.page_label if seg.page_label is not None else str(seg.page_index)
            pieces.append(f"[p.{marker_page}] ")
            cursor = seg.span.start
        if seg.page_index is not None:
            previous_page = seg.page_index
    pieces.append(doc.text[cursor : span.end])
    return "".join(pieces)


def _build_passage(
    doc: CanonicalDocument,
    doc_id: str,
    canonical_hash: str,
    span: Span,
    contributors: list[ScoredChunk],
    policy: Policy,
) -> Passage:
    section_path = _common_section_path(doc, span)
    label = policy.label.format(
        doc=doc_id,
        pages=_pages_string(doc, span),
        section=section_path[-1] if section_path else "",
    )
    return Passage(
        doc_id=doc_id,
        canonical_hash=canonical_hash,
        span=span,
        text=_passage_text(doc, span, policy),
        label=label,
        pages=tuple(doc.segments.pages_in(span)),
        section_path=section_path,
        best_score=max(hit.score for hit in contributors),
        source_chunk_ids=tuple(hit.chunk.chunk_id for hit in contributors),
    )


def _grow_one_paragraph(doc: CanonicalDocument, span: Span) -> Span | None:
    """The span grown by one adjacent paragraph (preferring the following
    one), or None when nothing adjacent is admissible."""
    index = doc.boundary_index
    if index is None or not index.paragraph_starts:
        return None
    starts, ends = index.paragraph_starts, index.paragraph_ends
    after = bisect_right(starts, span.end)
    if after < len(starts):
        extension = Span(span.end, ends[after])
        if not _gap_is_blocked(doc, extension):
            return Span(span.start, ends[after])
    before = bisect_right(starts, span.start - 1) - 1
    if before >= 0 and ends[before] <= span.start:
        extension = Span(starts[before], span.start)
        if not _gap_is_blocked(doc, extension):
            return Span(starts[before], span.end)
    return None


def _expand_to_budget(
    surviving: list[Passage],
    groups: dict[tuple[str, str], list[ScoredChunk]],
    store: DocStoreProtocol,
    policy: Policy,
    counter: Callable[[str], int],
    total: int,
) -> list[Passage]:
    """Grow passages paragraph-by-paragraph, best score first, while the
    grown set still fits the budget and never overlaps a sibling passage."""
    passages = list(surviving)
    progressed = True
    while progressed and total < policy.budget_tokens:
        progressed = False
        for idx in sorted(range(len(passages)), key=lambda i: -passages[i].best_score):
            passage = passages[idx]
            doc = store.get(passage.doc_id)
            grown_span = _grow_one_paragraph(doc, passage.span)
            if grown_span is None:
                continue
            if any(
                i != idx
                and passages[i].doc_id == passage.doc_id
                and passages[i].span.overlaps(grown_span)
                for i in range(len(passages))
            ):
                continue
            group = groups[(passage.doc_id, passage.canonical_hash)]
            contributors = [h for h in group if h.chunk.span.overlaps(grown_span)]
            contributors.sort(key=lambda hit: hit.chunk.span)
            grown = _build_passage(
                doc, passage.doc_id, passage.canonical_hash, grown_span, contributors, policy
            )
            new_total = total - counter(passage.render()) + counter(grown.render())
            if new_total > policy.budget_tokens:
                continue
            passages[idx] = grown
            total = new_total
            progressed = True
    return passages


def stitch(
    hits: Sequence[ScoredChunk | tuple[Chunk, float]],
    store: DocStoreProtocol,
    policy: Policy | None = None,
) -> Sequence[Passage]:
    """Merge retrieved chunks into ordered, budgeted, labelled passages."""
    active = policy if policy is not None else Policy()
    scored = [hit if isinstance(hit, ScoredChunk) else ScoredChunk(*hit) for hit in hits]

    if active.relative_score_floor is not None and scored:
        floor = active.relative_score_floor * max(hit.score for hit in scored)
        scored = [hit for hit in scored if hit.score >= floor]

    groups: dict[tuple[str, str], list[ScoredChunk]] = {}
    for hit in scored:
        groups.setdefault((hit.chunk.doc_id, hit.chunk.canonical_hash), []).append(hit)

    passages: list[Passage] = []
    for (doc_id, expected_hash), group in groups.items():
        doc = store.get(doc_id)
        if doc.canonical_hash != expected_hash:
            raise CanonicalHashMismatchError(
                f"chunk canonical_hash {expected_hash!r} does not match stored "
                f"document {doc.canonical_hash!r} for doc_id {doc_id!r}"
            )

        merged = _merge_touching([hit.chunk.span for hit in group])
        bridged = _bridge(doc, merged, active)
        snapped = _merge_touching([_snap(doc, span, active) for span in bridged])

        for span in snapped:
            contributors = [hit for hit in group if hit.chunk.span.overlaps(span)]
            contributors.sort(key=lambda hit: hit.chunk.span)
            passages.append(_build_passage(doc, doc_id, expected_hash, span, contributors, active))

    # Per-document passage cap: keep only the best-scored passages per doc.
    if active.max_passages_per_doc is not None:
        kept_ids: set[int] = set()
        for doc_key in {p.doc_id for p in passages}:
            doc_passages = sorted(
                (p for p in passages if p.doc_id == doc_key), key=lambda p: -p.best_score
            )
            kept_ids.update(id(p) for p in doc_passages[: active.max_passages_per_doc])
        passages = [p for p in passages if id(p) in kept_ids]

    # Budget: labels included; drop whole passages from the low-score end.
    counter = active.token_counter if active.token_counter is not None else _default_token_counter
    costs = [counter(p.render()) for p in passages]
    surviving_idx = list(range(len(passages)))
    total = sum(costs)
    while surviving_idx and total > active.budget_tokens:
        lowest = min(surviving_idx, key=lambda i: passages[i].best_score)
        surviving_idx.remove(lowest)
        total -= costs[lowest]
    surviving = [passages[i] for i in surviving_idx]

    if active.expand_to_budget:
        surviving = _expand_to_budget(surviving, groups, store, active, counter, total)

    # Order: best document score across documents, position within a document.
    doc_rank: dict[str, float] = {}
    for passage in surviving:
        current = doc_rank.get(passage.doc_id, float("-inf"))
        doc_rank[passage.doc_id] = max(current, passage.best_score)
    surviving.sort(key=lambda p: (-doc_rank[p.doc_id], p.doc_id, p.span.start))

    # Discontinuity markers between non-contiguous passages of one document.
    # Markers cost tokens too (the M6.1 801/800 overrun under an exact
    # counter), so the budget is re-enforced on the marked rendering: drop
    # whole passages from the low-score end until the final render holds.
    while True:
        final = _assign_markers(surviving, active)
        if not final or sum(counter(p.render()) for p in final) <= active.budget_tokens:
            return final
        lowest = min(range(len(surviving)), key=lambda i: surviving[i].best_score)
        del surviving[lowest]


def _assign_markers(surviving: Sequence[Passage], active: Policy) -> list[Passage]:
    final: list[Passage] = []
    for passage in surviving:
        if (
            final
            and final[-1].doc_id == passage.doc_id
            and final[-1].canonical_hash == passage.canonical_hash
            and not final[-1].span.touches(passage.span)
        ):
            passage = replace(passage, leading_marker=active.discontinuity_marker)
        final.append(passage)
    return final
