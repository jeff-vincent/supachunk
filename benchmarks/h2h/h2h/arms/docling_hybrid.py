"""``docling-hybrid`` arm: Docling parse + ``HybridChunker``, the
Docling-native baseline (the comparison that matters on PDFs — anyone using
Docling gets the parser's share without supachunk).

Vendor path as documented: ``HybridChunker`` over the ``DoclingDocument``
(``max_tokens`` carried by the tokenizer object — the harness pins
``OpenAITokenizer(cl100k_base)`` so chunk size shares the budget's units),
embedding ``contextualize(chunk)`` or raw chunk text (grid parameter), and
returning the contextualized text with pages from chunk provenance.
Docling provenance pages are one-indexed; the harness is zero-indexed.

Runs only where Docling can parse the source: the arm parses
``PreparedDoc.source_path`` itself (disk-cached as ``<file>.dldoc.json``).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from h2h.index import ExactIndex
from h2h.packing import BudgetPacker
from h2h.types import ArmResult, BuildStats, Embedder, Passage, PreparedCorpus, RetrievedUnit


def load_docling_document(path: Path) -> Any:
    """Convert with the full Docling pipeline, cached next to the source."""
    from docling_core.types.doc.document import DoclingDocument

    cache = path.with_suffix(path.suffix + ".dldoc.json")
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        return DoclingDocument.model_validate_json(cache.read_text(encoding="utf-8"))
    from docling.document_converter import DocumentConverter

    document = DocumentConverter().convert(str(path)).document
    cache.write_text(document.model_dump_json(), encoding="utf-8")
    return document


def make_chunker(max_tokens: int, merge_peers: bool) -> Any:
    import tiktoken
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer

    from h2h.tokens import get_encoding

    _ = tiktoken  # the tokenizer wrapper needs the module importable
    return HybridChunker(
        tokenizer=OpenAITokenizer(tokenizer=get_encoding(), max_tokens=max_tokens),
        merge_peers=merge_peers,
    )


def chunk_pages_zero_indexed(chunk: Any) -> tuple[int, ...] | None:
    """Zero-indexed pages from chunk provenance (Docling is one-indexed)."""
    pages: list[int] = []
    for item in getattr(chunk.meta, "doc_items", []) or []:
        for prov in getattr(item, "prov", []) or []:
            page = int(prov.page_no) - 1
            if page not in pages:
                pages.append(page)
    return tuple(pages) or None


class DoclingHybridArm:
    id = "docling-hybrid"

    def __init__(self) -> None:
        self._index = ExactIndex()
        self._embedder: Embedder | None = None
        self._params: dict[str, Any] = {}
        self._units: list[RetrievedUnit] = []
        self._display: list[str] = []
        self._pages: list[tuple[int, ...] | None] = []

    def build(
        self, corpus: PreparedCorpus, embedder: Embedder, params: dict[str, Any]
    ) -> BuildStats:
        started = time.monotonic()
        self._embedder = embedder
        self._params = dict(params)
        chunker = make_chunker(
            int(params.get("max_tokens", 256)), bool(params.get("merge_peers", True))
        )
        contextualized = params.get("embedded_text", "contextualized") == "contextualized"
        self._units = []
        self._display = []
        self._pages = []
        embed_texts: list[str] = []
        for doc in corpus:  # type: ignore[attr-defined]
            if doc.source_path is None:
                raise ValueError(f"docling-hybrid needs a source file for {doc.doc_id!r}")
            document = load_docling_document(doc.source_path)
            for seq, chunk in enumerate(chunker.chunk(document)):
                display = chunker.contextualize(chunk)
                self._units.append(RetrievedUnit(doc.doc_id, chunk.text, seq, 0.0))
                self._display.append(display)
                self._pages.append(chunk_pages_zero_indexed(chunk))
                embed_texts.append(display if contextualized else chunk.text)
        vectors = embedder.encode_passages(embed_texts)
        self._index = ExactIndex()
        self._index.add([str(i) for i in range(len(self._units))], vectors)
        return BuildStats(embedded_units=len(self._units), build_seconds=time.monotonic() - started)

    def retrieve(self, query: str, budget_tokens: int) -> ArmResult:
        if self._embedder is None:
            raise RuntimeError("arm docling-hybrid not built")
        t0 = time.monotonic()
        vector = self._embedder.encode_query(query)
        hits = self._index.search(vector, int(self._params.get("k", 5)))
        t1 = time.monotonic()
        retrieved = []
        passages = []
        for unit_id, score in hits:
            i = int(unit_id)
            unit = self._units[i]
            retrieved.append(RetrievedUnit(unit.doc_id, unit.text, unit.locator, score))
            passages.append(
                Passage(text=self._display[i], doc_id=unit.doc_id, pages=self._pages[i])
            )
        packer = BudgetPacker(
            self._params.get("packer", "whole"), header=self._params.get("header", "none")
        )
        packed = packer.pack(passages, budget_tokens)
        t2 = time.monotonic()
        return ArmResult(
            context=packed.context,
            passages=packed.passages,
            retrieved=retrieved,
            timings={"search_s": t1 - t0, "assemble_s": t2 - t1},
        )
