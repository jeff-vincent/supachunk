"""semchunk adapter.

Requires the ``supachunk[semchunk]`` extra. semchunk returns verbatim slices,
so alignment is typically exact.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

    from supachunk.adapters.base import AlignConfig
    from supachunk.canonical import CanonicalDocument
    from supachunk.chunk import Chunk

__all__ = ["align_semchunk"]


def align_semchunk(
    doc: CanonicalDocument,
    chunker: Any,
    *,
    doc_id: str,
    config: AlignConfig | None = None,
) -> Sequence[Chunk]:
    """Run a semchunk chunker over ``doc.text`` and align its output."""
    raise NotImplementedError
