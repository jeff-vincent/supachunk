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

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from supachunk.chunk import Chunk
    from supachunk.spans import Span
    from supachunk.store.base import DocStoreProtocol

__all__ = ["DEFAULT_LABEL_TEMPLATE", "Passage", "Policy", "ScoredChunk", "stitch"]

#: Default label template; ``pages`` are PDF page indexes unless printed labels
#: are available (the template must state which it uses — spec section 11).
DEFAULT_LABEL_TEMPLATE = "[{doc} · p.{pages} · §{section}]"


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

    def render(self) -> str:
        """Label plus text, ready to join into the LLM context."""
        raise NotImplementedError


def stitch(
    hits: Sequence[ScoredChunk | tuple[Chunk, float]],
    store: DocStoreProtocol,
    policy: Policy | None = None,
) -> Sequence[Passage]:
    """Merge retrieved chunks into ordered, budgeted, labelled passages."""
    raise NotImplementedError
