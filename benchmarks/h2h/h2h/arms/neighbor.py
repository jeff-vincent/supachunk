"""``neighbor`` arm: in-house reference — top-k with ±1 stored neighbours,
interval-merged per document (the fair-assembly version from M6.1). Kept for
continuity; not an industry system."""

from __future__ import annotations

from typing import Any

from h2h.arms.base import ExactSearchArm, token_splitter
from h2h.packing import BudgetPacker
from h2h.types import Passage, PreparedCorpus, RetrievedUnit


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


class NeighborArm(ExactSearchArm):
    id = "neighbor"

    def __init__(self) -> None:
        super().__init__()
        self._chunks: dict[str, list[str]] = {}

    def _make_units(
        self, corpus: PreparedCorpus, params: dict[str, Any]
    ) -> tuple[list[RetrievedUnit], list[str]]:
        splitter = token_splitter(
            int(params.get("chunk_tokens", 256)), float(params.get("overlap_ratio", 0.0))
        )
        self._chunks = {}
        units: list[RetrievedUnit] = []
        for doc in corpus:  # type: ignore[attr-defined]
            chunks = splitter.split_text(doc.raw_text)
            self._chunks[doc.doc_id] = chunks
            for seq, text in enumerate(chunks):
                units.append(RetrievedUnit(doc.doc_id, text, seq, 0.0))
        return units, [u.text for u in units]

    def _assemble(
        self, hits: list[tuple[RetrievedUnit, float]], budget_tokens: int
    ) -> tuple[str, list[Passage]]:
        per_doc: dict[str, list[tuple[int, int]]] = {}
        for unit, _ in hits:
            seq = int(unit.locator) if not isinstance(unit.locator, tuple) else unit.locator[0]
            per_doc.setdefault(unit.doc_id, []).append((max(0, seq - 1), seq + 1))
        groups: list[tuple[float, Passage]] = []
        for doc_id, intervals in per_doc.items():
            chunks = self._chunks[doc_id]
            for lo, hi in merge_intervals(intervals):
                hi = min(hi, len(chunks) - 1)
                score = max(
                    s
                    for unit, s in hits
                    if unit.doc_id == doc_id and lo <= int(unit.locator) <= hi  # type: ignore[arg-type]
                )
                groups.append((score, Passage("\n".join(chunks[lo : hi + 1]), doc_id)))
        groups.sort(key=lambda g: -g[0])
        packer = BudgetPacker(
            self._params.get("packer", "whole"), header=self._params.get("header", "none")
        )
        packed = packer.pack([p for _, p in groups], budget_tokens)
        return packed.context, packed.passages
