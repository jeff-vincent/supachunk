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
    """Tokenizer-agnostic estimate: roughly four characters per token."""
    return max(1, (len(text) + 3) // 4)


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
            section_path = _common_section_path(doc, span)
            label = active.label.format(
                doc=doc_id,
                pages=_pages_string(doc, span),
                section=section_path[-1] if section_path else "",
            )
            passages.append(
                Passage(
                    doc_id=doc_id,
                    canonical_hash=expected_hash,
                    span=span,
                    text=_passage_text(doc, span, active),
                    label=label,
                    pages=tuple(doc.segments.pages_in(span)),
                    section_path=section_path,
                    best_score=max(hit.score for hit in contributors),
                    source_chunk_ids=tuple(hit.chunk.chunk_id for hit in contributors),
                )
            )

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

    # Order: best document score across documents, position within a document.
    doc_rank: dict[str, float] = {}
    for passage in surviving:
        current = doc_rank.get(passage.doc_id, float("-inf"))
        doc_rank[passage.doc_id] = max(current, passage.best_score)
    surviving.sort(key=lambda p: (-doc_rank[p.doc_id], p.doc_id, p.span.start))

    # Discontinuity markers between non-contiguous passages of one document.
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
