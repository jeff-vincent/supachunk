"""Arm base: shared build/search plumbing over the parity-contract pieces.

Subclasses implement ``_make_units`` (what gets embedded) and ``_assemble``
(how retrieved units become the final context). Everything else — the shared
embedder, exact search, deterministic retrieval — is common, so no arm can
differ in retrieval machinery (SPEC section 3, items 1-2).
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from h2h.index import ExactIndex
from h2h.types import ArmResult, BuildStats, Embedder, Passage, PreparedCorpus, RetrievedUnit

DEFAULT_K = 5


class ExactSearchArm(ABC):
    """Build an exact cosine index over the arm's units; retrieve + assemble."""

    id = "base"

    def __init__(self) -> None:
        self._index = ExactIndex()
        self._embedder: Embedder | None = None
        self._params: dict[str, Any] = {}
        self._units: list[RetrievedUnit] = []

    @abstractmethod
    def _make_units(
        self, corpus: PreparedCorpus, params: dict[str, Any]
    ) -> tuple[list[RetrievedUnit], list[str]]:
        """(units, embed_texts): embed_texts[i] is what unit i embeds as."""

    @abstractmethod
    def _assemble(
        self, hits: list[tuple[RetrievedUnit, float]], budget_tokens: int
    ) -> tuple[str, list[Passage]]:
        """Final context and its passages from scored units."""

    def build(
        self, corpus: PreparedCorpus, embedder: Embedder, params: dict[str, Any]
    ) -> BuildStats:
        started = time.monotonic()
        self._embedder = embedder
        self._params = dict(params)
        self._units, embed_texts = self._make_units(corpus, self._params)
        vectors = embedder.encode_passages(embed_texts)
        self._index = ExactIndex()
        self._index.add([str(i) for i in range(len(self._units))], vectors)
        return BuildStats(embedded_units=len(self._units), build_seconds=time.monotonic() - started)

    def retrieve(self, query: str, budget_tokens: int) -> ArmResult:
        if self._embedder is None:
            raise RuntimeError(f"arm {self.id!r} not built")
        t0 = time.monotonic()
        vector = self._embedder.encode_query(query)
        t1 = time.monotonic()
        k = int(self._params.get("k", DEFAULT_K))
        hits = [
            (self._units[int(unit_id)], score) for unit_id, score in self._index.search(vector, k)
        ]
        t2 = time.monotonic()
        context, passages = self._assemble(hits, budget_tokens)
        t3 = time.monotonic()
        retrieved = [
            RetrievedUnit(unit.doc_id, unit.text, unit.locator, score) for unit, score in hits
        ]
        return ArmResult(
            context=context,
            passages=passages,
            retrieved=retrieved,
            timings={"embed_query_s": t1 - t0, "search_s": t2 - t1, "assemble_s": t3 - t2},
        )

    def native_unit_keys(self) -> list[tuple[object, str]]:
        """(native identity, embedded text) per unit, for M10. The default
        identity is positional (doc, locator); arms with stable content-
        addressed identities override (supachunk: chunk_id)."""
        return [((unit.doc_id, unit.locator), unit.text) for unit in self._units]


def token_splitter(chunk_tokens: int, overlap_ratio: float = 0.0) -> Any:
    """The shared chunker for raw-text arms and supachunk alignment: LangChain
    ``RecursiveCharacterTextSplitter`` measured in cl100k_base tokens, so
    "chunk size" means the same thing in every arm's grid."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    return RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        encoding_name="cl100k_base",
        chunk_size=chunk_tokens,
        chunk_overlap=int(chunk_tokens * overlap_ratio),
    )
