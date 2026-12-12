"""Corpus loaders (T2): one ``PreparedCorpus`` feeds every arm's condition.

Wraps the proven M6 loaders (``benchmarks/real_corpus.py`` markdown parsing,
``benchmarks/pdf_corpus.py`` Docling-with-furniture + pypdf + disk cache)
rather than forking them — one source of truth for parser handling. The
``benchmarks/`` directory is put on ``sys.path`` for those imports.

Condition B (as shipped): each arm takes its vendor path's input —
``raw_text``/``raw_pages`` for raw-text arms, ``items`` for supachunk,
the PDF path itself for docling-hybrid. Condition A (matched input):
:func:`prepare_input` yields identical cleaned per-page text for every arm.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from supachunk import ParserItem

BENCHMARKS_DIR = Path(__file__).resolve().parents[3]

__all__ = [
    "PreparedCorpusData",
    "PreparedDoc",
    "bench_module",
    "prepare_input",
]


def bench_module(name: str) -> ModuleType:
    """Import a module from ``benchmarks/`` (scoring, real_corpus, pdf_corpus)."""
    path = str(BENCHMARKS_DIR)
    if path not in sys.path:
        sys.path.insert(0, path)
    return importlib.import_module(name)


@dataclass(frozen=True)
class PreparedDoc:
    """One source document in every representation the conditions need."""

    doc_id: str
    raw_text: str  # condition-B input for raw-text arms (pypdf join / markdown file)
    items: tuple[ParserItem, ...]  # parser-typed items (Docling or Markdown structure)
    raw_pages: tuple[str, ...] | None = None  # pypdf per-page text; None for Markdown
    source_path: Path | None = None  # original file; docling-hybrid parses PDFs itself


@dataclass(frozen=True)
class PreparedCorpusData:
    """Concrete ``PreparedCorpus`` (types.py protocol)."""

    corpus_id: str
    docs: tuple[PreparedDoc, ...]

    def doc_ids(self) -> Sequence[str]:
        return [d.doc_id for d in self.docs]

    def __getitem__(self, doc_id: str) -> PreparedDoc:
        for doc in self.docs:
            if doc.doc_id == doc_id:
                return doc
        raise KeyError(doc_id)

    def __iter__(self) -> Iterator[PreparedDoc]:
        return iter(self.docs)

    def __len__(self) -> int:
        return len(self.docs)


def prepare_input(doc: PreparedDoc) -> list[tuple[int | None, str]]:
    """Condition A: cleaned per-page text, identical for every arm (E3).

    Docling typed items with parser-typed furniture removed, grouped by
    zero-indexed page (``None`` for unpaged sources), item texts joined with
    blank lines in reading order.
    """
    from supachunk.canonical import FURNITURE_ITEM_TYPES

    pages: list[tuple[int | None, list[str]]] = []
    for item in doc.items:
        if item.item_type in FURNITURE_ITEM_TYPES:
            continue
        if not pages or pages[-1][0] != item.page_index:
            pages.append((item.page_index, []))
        pages[-1][1].append(item.text)
    return [(page, "\n\n".join(texts)) for page, texts in pages]
