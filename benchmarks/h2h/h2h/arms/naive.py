"""``naive`` arm: LangChain ``RecursiveCharacterTextSplitter`` over raw text,
top-k chunks joined in score order through the shared ``BudgetPacker``."""

from __future__ import annotations

from typing import Any

from h2h.arms.base import ExactSearchArm, token_splitter
from h2h.packing import BudgetPacker
from h2h.types import Passage, PreparedCorpus, RetrievedUnit


class NaiveArm(ExactSearchArm):
    id = "naive"

    def _make_units(
        self, corpus: PreparedCorpus, params: dict[str, Any]
    ) -> tuple[list[RetrievedUnit], list[str]]:
        splitter = token_splitter(
            int(params.get("chunk_tokens", 256)), float(params.get("overlap_ratio", 0.0))
        )
        units: list[RetrievedUnit] = []
        for doc in corpus:  # type: ignore[attr-defined]
            for seq, text in enumerate(splitter.split_text(doc.raw_text)):
                units.append(RetrievedUnit(doc.doc_id, text, seq, 0.0))
        return units, [u.text for u in units]

    def _assemble(
        self, hits: list[tuple[RetrievedUnit, float]], budget_tokens: int
    ) -> tuple[str, list[Passage]]:
        packer = BudgetPacker(
            self._params.get("packer", "whole"), header=self._params.get("header", "none")
        )
        passages = [Passage(unit.text, unit.doc_id) for unit, _ in hits]  # score order
        packed = packer.pack(passages, budget_tokens)
        return packed.context, packed.passages
