"""supachunk arms: ``sc`` (default stitch), ``sc+expand``, ``sc-sent``.

The library runs as shipped: build_canonical (conservative cleaner),
align over the shared token splitter (``sc``/``sc+expand``) or
sentence-granularity chunks from the boundary index (``sc-sent``), in-memory
DocStore, and stitch() with the harness tokenizer plugged into
``Policy(token_counter=...)`` (parity item 3). The counter adds a +2
separator reserve per counted string — the proven bound from M6.1 — so the
rendered context (passages joined with a blank line) never overruns.
"""

from __future__ import annotations

from typing import Any

from h2h.arms.base import ExactSearchArm, token_splitter
from h2h.tokens import count_tokens
from h2h.types import Passage, PreparedCorpus, RetrievedUnit
from supachunk import Chunk, Policy, build_canonical, stitch
from supachunk.store.memory import DocStore

PASSAGE_SEPARATOR = "\n\n"


def _counter_with_separator_reserve(text: str) -> int:
    return count_tokens(text) + 2


class SupachunkArm(ExactSearchArm):
    id = "sc"
    expand_to_budget = False
    sentence_units = False

    def __init__(self) -> None:
        super().__init__()
        self._store = DocStore()
        self._chunk_by_key: dict[tuple[str, tuple[int, int]], Chunk] = {}

    def _make_units(
        self, corpus: PreparedCorpus, params: dict[str, Any]
    ) -> tuple[list[RetrievedUnit], list[str]]:
        self._store = DocStore()
        self._chunk_by_key = {}
        units: list[RetrievedUnit] = []
        embed_texts: list[str] = []
        splitter = token_splitter(
            int(params.get("chunk_tokens", 256)), float(params.get("overlap_ratio", 0.0))
        )
        for doc in corpus:  # type: ignore[attr-defined]
            canonical = build_canonical(doc.items)
            self._store.put(doc.doc_id, canonical)
            chunks = (
                self._sentence_chunks(doc.doc_id, canonical)
                if self.sentence_units
                else list(align_splitter(canonical, splitter, doc.doc_id))
            )
            for chunk in chunks:
                span = (chunk.span.start, chunk.span.end)
                self._chunk_by_key[(doc.doc_id, span)] = chunk
                units.append(RetrievedUnit(doc.doc_id, chunk.display_text, span, 0.0))
                embed_texts.append(chunk.embed_text)
        return units, embed_texts

    def native_unit_keys(self) -> list[tuple[object, str]]:
        """supachunk's re-embedding identity is normalized chunk content plus
        the occurrence ordinal within the document (schema-v2 semantics, M6
        stability measurement) — not the span position, and not the full
        chunk_id, which deliberately binds the document hash for resolve-time
        integrity. Span locators would charge supachunk positional costs its
        identity scheme is designed to avoid (review fix)."""
        from collections import Counter

        from supachunk.ids import normalize_for_id

        occurrences: dict[str, Counter[str]] = {}
        out: list[tuple[object, str]] = []
        for unit in self._units:
            chunk = self._chunk_by_key[(unit.doc_id, unit.locator)]  # type: ignore[index]
            normalized = normalize_for_id(chunk.embed_text)
            counter = occurrences.setdefault(unit.doc_id, Counter())
            key = (unit.doc_id, normalized, counter[normalized])
            counter[normalized] += 1
            out.append((key, chunk.embed_text))
        return out

    def _sentence_chunks(self, doc_id: str, canonical: Any) -> list[Chunk]:
        from collections import Counter

        from supachunk import Span
        from supachunk.adapters.base import chunk_from_span

        index = canonical.boundary_index
        assert index is not None
        occurrences: Counter[str] = Counter()
        return [
            chunk_from_span(
                canonical, doc_id=doc_id, span=Span(start, end), occurrences=occurrences
            )
            for start, end in zip(index.sentence_starts, index.sentence_ends, strict=True)
        ]

    def _policy(self, budget_tokens: int) -> Policy:
        params = self._params
        return Policy(
            gap=int(params.get("gap", 200)),
            budget_tokens=budget_tokens,
            snap="sentence",
            token_counter=_counter_with_separator_reserve,
            expand_to_budget=bool(params.get("expand_to_budget", self.expand_to_budget)),
            relative_score_floor=params.get("relative_score_floor"),
            max_passages_per_doc=params.get("max_passages_per_doc"),
        )

    def _assemble(
        self, hits: list[tuple[RetrievedUnit, float]], budget_tokens: int
    ) -> tuple[str, list[Passage]]:
        scored = [
            (self._chunk_by_key[(unit.doc_id, unit.locator)], score)  # type: ignore[index]
            for unit, score in hits
        ]
        passages = stitch(scored, self._store, self._policy(budget_tokens))
        rendered = [
            Passage(
                text=p.render(),
                doc_id=p.doc_id,
                pages=tuple(p.pages) if p.pages else None,
                section=" > ".join(p.section_path) if p.section_path else None,
            )
            for p in passages
        ]
        return PASSAGE_SEPARATOR.join(p.text for p in rendered), rendered


def align_splitter(canonical: Any, splitter: Any, doc_id: str) -> Any:
    from supachunk.adapters.langchain import align_langchain

    return align_langchain(canonical, splitter, doc_id=doc_id)


class SupachunkExpandArm(SupachunkArm):
    id = "sc+expand"
    expand_to_budget = True


class SupachunkSentenceArm(SupachunkArm):
    id = "sc-sent"
    sentence_units = True
