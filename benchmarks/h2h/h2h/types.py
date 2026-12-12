"""Shared harness types (SPEC section 10).

Conventions enforced harness-wide:

- Page numbers are **zero-indexed** everywhere; adapters convert (Docling
  provenance is one-indexed, FinanceBench ``evidence_page_num`` is already
  zero-indexed).
- ``ArmResult.context`` is exactly the string sent to the LLM and the only
  string ever tokenized for budget and token metrics.
- ``Arm.retrieve`` is deterministic for a fixed build.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class Passage:
    """One rendered passage of the final context."""

    text: str
    doc_id: str
    pages: tuple[int, ...] | None = None  # zero-indexed PDF pages; None = no page metadata
    section: str | None = None


@dataclass(frozen=True)
class RetrievedUnit:
    """One unit the arm's retriever returned, before assembly."""

    doc_id: str
    text: str
    locator: tuple[int, int] | int  # canonical span or sequence number
    score: float


@dataclass
class ArmResult:
    """What one arm produced for one query at one budget."""

    context: str  # exactly what is sent to the LLM; the only string tokenized
    passages: list[Passage]  # for soft coverage and page attribution
    retrieved: list[RetrievedUnit]  # for assembly-loss and retrieval-miss attribution
    timings: dict[str, float] = field(default_factory=dict)


@dataclass
class BuildStats:
    """Ingest-time accounting for one arm on one corpus."""

    embedded_units: int
    build_seconds: float
    index_bytes: int | None = None
    extra: dict[str, float] = field(default_factory=dict)


class Embedder(Protocol):
    """Shared embedding interface; T1's ``CachedEmbedder`` implements it.

    Identical text must get identical vectors across every arm
    (parity contract item 1).
    """

    model_id: str

    def encode_passages(self, texts: Sequence[str]) -> list[list[float]]: ...

    def encode_query(self, text: str) -> list[float]: ...


class PreparedCorpus(Protocol):
    """Per-document inputs for every condition (T2 implements).

    Exposes each source document as raw per-page text (pypdf), Docling typed
    items (disk-cached) or Markdown, so every arm takes its condition-B input
    from one place and condition A uses one shared ``prepare_input()``.
    """

    @property
    def corpus_id(self) -> str: ...

    def doc_ids(self) -> Sequence[str]: ...


class Arm(Protocol):
    """The only interface arms implement (SPEC sections 10 and 12)."""

    id: str

    def build(
        self, corpus: PreparedCorpus, embedder: Embedder, params: dict[str, Any]
    ) -> BuildStats: ...

    def retrieve(self, query: str, budget_tokens: int) -> ArmResult: ...
