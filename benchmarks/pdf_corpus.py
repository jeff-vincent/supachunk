"""Docling PDF loading: real PDFs -> typed ParserItems with pages/furniture.

This is the harness for the corpus where supachunk's product claims live
(page labels, furniture cleaning, cross-page handling on real input). It is
exercised by ``test_pdf_corpus.py``, which skips unless:

1. ``docling`` is installed (heavy: layout models) — ``pip install docling``;
2. PDFs are placed in ``benchmarks/data/pdf/``;
3. gold evidence exists in ``benchmarks/pdf_gold.jsonl`` (same format as
   ``real_gold.jsonl``, with ``doc_id`` = the PDF filename stem).

Docling labels map directly onto supachunk item types, which is the point:
parser-typed furniture lets the default cleaner work on real documents.
"""

from __future__ import annotations

import json
from pathlib import Path

from corpus import BenchDoc, BenchQuery

from supachunk import ItemType, ParserItem

PDF_DIR = Path(__file__).parent / "data" / "pdf"
PDF_GOLD_FILE = Path(__file__).parent / "pdf_gold.jsonl"

_LABEL_MAP = {
    "section_header": ItemType.HEADING,
    "title": ItemType.HEADING,
    "text": ItemType.PARAGRAPH,
    "paragraph": ItemType.PARAGRAPH,
    "list_item": ItemType.PARAGRAPH,
    "table": ItemType.TABLE,
    "caption": ItemType.CAPTION,
    "footnote": ItemType.FOOTNOTE,
    "page_header": ItemType.PAGE_HEADER,
    "page_footer": ItemType.PAGE_FOOTER,
    "page_number": ItemType.PAGE_NUMBER,
}


def load_docling_pdf(doc_id: str, path: Path) -> BenchDoc:
    """Parse a PDF two ways:

    - ``items``: Docling-typed items from the body **and furniture** content
      layers (furniture is where Docling puts page headers/footers — exactly
      the typed-furniture contract supachunk's cleaner relies on). Page
      labels are left unset: these documents' printed numbering (proceedings
      page ranges, roman front matter) differs from PDF indexes, and claiming
      otherwise would fake the provenance.
    - ``raw_pages``: plain pypdf text extraction per page — what a naive
      pipeline actually ships: running furniture inline, two-column
      interleaving, hyphenated line breaks.

    Conversions are disk-cached next to the PDF (keyed by mtime) because
    Docling layout analysis costs seconds per document.
    """
    import pickle

    cache = path.with_suffix(".parsed.pkl")
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        cached: BenchDoc = pickle.loads(cache.read_bytes())
        return cached

    doc = _convert_pdf(doc_id, path)
    cache.write_bytes(pickle.dumps(doc))
    return doc


def _convert_pdf(doc_id: str, path: Path) -> BenchDoc:
    from docling.document_converter import DocumentConverter
    from docling_core.types.doc.document import ContentLayer
    from pypdf import PdfReader

    result = DocumentConverter().convert(str(path))
    document = result.document

    items: list[ParserItem] = []
    section: list[str] = []
    for element, _level in document.iterate_items(
        included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE},
        traverse_pictures=False,
    ):
        label = str(getattr(element, "label", "text")).split(".")[-1].lower()
        text = getattr(element, "text", "") or ""
        if hasattr(element, "export_to_markdown") and label == "table":
            text = element.export_to_markdown(doc=document)
        if not text.strip():
            continue
        prov = getattr(element, "prov", None)
        page_index = prov[0].page_no - 1 if prov else None
        item_type = _LABEL_MAP.get(label, ItemType.PARAGRAPH)
        if item_type is ItemType.HEADING:
            section = [text.strip()]
        items.append(
            ParserItem(
                text,
                item_type=item_type,
                page_index=page_index,
                section_path=tuple(section),
            )
        )

    reader = PdfReader(str(path))
    raw_pages = [page.extract_text() or "" for page in reader.pages]
    return BenchDoc(doc_id=doc_id, product=doc_id, items=items, raw_pages=raw_pages or [""])


def load_pdf_corpus() -> tuple[list[BenchDoc], list[BenchQuery]]:
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(
            f"no PDFs in {PDF_DIR}; add PDFs and gold evidence in {PDF_GOLD_FILE}"
        )
    if not PDF_GOLD_FILE.exists():
        raise FileNotFoundError(f"no gold file at {PDF_GOLD_FILE}")
    docs = [load_docling_pdf(path.stem, path) for path in pdfs]
    queries = []
    for line in PDF_GOLD_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        pages = tuple(raw.get("pages", [raw["page"]] if "page" in raw else []))
        queries.append(
            BenchQuery(
                text=raw["query"],
                doc_id=raw["doc_id"],
                category=raw.get("category", "pdf"),
                required_phrases=tuple(raw["required_phrases"]),
                expected_pages=pages,
            )
        )
    return docs, queries
