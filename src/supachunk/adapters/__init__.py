"""Splitter adapters: align any splitter's output to spans in canonical text.

Spec section 7 (P0, "Splitter adapters"). The core :func:`align` handles
splitters that return verbatim slices; per-splitter modules normalize other
output shapes (and are the place for splitter-specific quirks). Adapters import
their splitter lazily, so the core stays dependency-free.
"""

from __future__ import annotations

from supachunk.adapters.base import AlignConfig, align

__all__ = ["AlignConfig", "align"]
