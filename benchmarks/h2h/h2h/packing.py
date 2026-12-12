"""Shared budget packing (SPEC 3.1; parity contract item 4).

Arms with native budget handling (supachunk) use it; every other arm goes
through this packer so budget behavior is tuned, not hard-coded. Variants
(a tunable parameter chosen on DEV per arm):

- ``whole``: add passages in the arm's native rank order, skipping any that
  would overflow, until the budget is used.
- ``truncate``: as ``whole``, but the first passage that would overflow is
  cut at the last sentence boundary that fits and becomes the final passage;
  if not even one sentence fits, it is skipped and packing continues.

The rendering format (headers, separators) counts against the budget, and
tokens are measured on the string actually produced. ``enforce_budget`` is
the harness-side guard: overflow is a failure — the context is cut at the
budget before scoring and the event is counted.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from h2h.tokens import count_tokens, get_encoding
from h2h.types import Passage

PackerVariant = Literal["whole", "truncate"]
HeaderStyle = Literal["none", "doc"]

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass
class PackedContext:
    context: str  # the exact string to send; the only string tokenized
    passages: list[Passage]  # what made it in (truncated passage included, cut text)
    tokens: int
    skipped: int  # passages that would have overflowed
    truncated: bool  # whether the final passage was sentence-cut


class BudgetPacker:
    def __init__(
        self,
        variant: PackerVariant = "whole",
        *,
        separator: str = "\n\n",
        header: HeaderStyle = "none",
    ) -> None:
        if variant not in ("whole", "truncate"):
            raise ValueError(f"unknown packer variant {variant!r}")
        self.variant: PackerVariant = variant
        self.separator = separator
        self.header: HeaderStyle = header

    def _render_block(self, passage: Passage) -> str:
        if self.header == "doc":
            return f"[{passage.doc_id}]\n{passage.text}"
        return passage.text

    def _candidate(self, blocks: list[str], block: str) -> str:
        return self.separator.join([*blocks, block])

    def pack(self, passages: Sequence[Passage], budget_tokens: int) -> PackedContext:
        blocks: list[str] = []
        kept: list[Passage] = []
        skipped = 0
        truncated = False
        for passage in passages:
            block = self._render_block(passage)
            if count_tokens(self._candidate(blocks, block)) <= budget_tokens:
                blocks.append(block)
                kept.append(passage)
                continue
            if self.variant == "truncate" and not truncated:
                cut = self._truncate_to_fit(blocks, passage, budget_tokens)
                if cut is not None:
                    blocks.append(self._render_block(cut))
                    kept.append(cut)
                    truncated = True
                    break  # the truncated passage is final by definition
            skipped += 1
        context = self.separator.join(blocks)
        return PackedContext(
            context=context,
            passages=kept,
            tokens=count_tokens(context),
            skipped=skipped,
            truncated=truncated,
        )

    def _truncate_to_fit(
        self, blocks: list[str], passage: Passage, budget_tokens: int
    ) -> Passage | None:
        """Longest sentence-prefix of ``passage`` that fits; None if none does."""
        sentences = _SENTENCE_END.split(passage.text)
        best: str | None = None
        prefix = ""
        for sentence in sentences:
            candidate_text = f"{prefix} {sentence}".strip()
            block = self._render_block(
                Passage(candidate_text, passage.doc_id, passage.pages, passage.section)
            )
            if count_tokens(self._candidate(blocks, block)) > budget_tokens:
                break
            prefix = candidate_text
            best = candidate_text
        if best is None:
            return None
        return Passage(best, passage.doc_id, passage.pages, passage.section)


def enforce_budget(context: str, budget_tokens: int) -> tuple[str, bool]:
    """Hard guard applied to every arm's output before scoring.

    Returns the context cut at the budget and whether it overflowed
    (an overflow is counted as the arm's failure, SPEC 3.1).
    """
    enc = get_encoding()
    tokens = enc.encode(context, disallowed_special=())
    if len(tokens) <= budget_tokens:
        return context, False
    return enc.decode(tokens[:budget_tokens]), True
