"""Chonkie adapter.

Requires the ``supachunk[chonkie]`` extra. Chonkie chunk objects already carry
start/end indices; when present those are trusted and verified against
canonical text instead of re-searching.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

    from supachunk.adapters.base import AlignConfig
    from supachunk.canonical import CanonicalDocument
    from supachunk.chunk import Chunk

__all__ = ["align_chonkie"]


def align_chonkie(
    doc: CanonicalDocument,
    chunker: Any,
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Run a Chonkie chunker over ``doc.text`` and align its output."""
    raise NotImplementedError
