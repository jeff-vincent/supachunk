"""PDF corpus loading: Docling typed items + pypdf raw pages, disk-cached.

Wraps ``benchmarks/pdf_corpus.load_docling_pdf`` (the M6.2 loader that
ingests Docling's BODY **and FURNITURE** content layers and caches the
conversion as ``<pdf>.parsed.pkl`` keyed by mtime). ``raw_text`` joins the
pypdf pages — exactly the naive pipeline's input, ligatures, interleaved
furniture and all.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from h2h.corpora import PreparedCorpusData, PreparedDoc, bench_module

RAW_PAGE_SEPARATOR = "\n"


def pypdf_pages(path: Path) -> list[str]:
    """Plain pypdf per-page extraction (no Docling, no cache)."""
    from pypdf import PdfReader

    return [page.extract_text() or "" for page in PdfReader(str(path)).pages]


def load_pdf_doc(doc_id: str, path: Path) -> PreparedDoc:
    pdf_corpus = bench_module("pdf_corpus")
    bench_doc = pdf_corpus.load_docling_pdf(doc_id, path)
    raw_pages = tuple(bench_doc.raw_pages)
    return PreparedDoc(
        doc_id=doc_id,
        raw_text=RAW_PAGE_SEPARATOR.join(raw_pages),
        items=tuple(bench_doc.items),
        raw_pages=raw_pages,
        source_path=path,
    )


def load_pdf_corpus(
    corpus_id: str, pdf_dir: Path, *, doc_ids: Sequence[str] | None = None
) -> PreparedCorpusData:
    """Load PDFs in ``pdf_dir``; doc_id = filename stem.

    ``doc_ids`` restricts the index to exactly those documents — required for
    the FinanceBench public set, whose directory also holds the unreferenced
    filings used for the in-house corpus (review r1.2 item 4: loading the
    whole directory would contaminate the public index with in-house docs).
    """
    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if doc_ids is not None:
        wanted = set(doc_ids)
        pdfs = [p for p in pdfs if p.stem in wanted]
        missing = wanted - {p.stem for p in pdfs}
        if missing:
            raise FileNotFoundError(f"missing PDFs in {pdf_dir}: {sorted(missing)[:5]}...")
    if not pdfs:
        raise FileNotFoundError(f"no PDFs in {pdf_dir}")
    docs = tuple(load_pdf_doc(path.stem, path) for path in pdfs)
    return PreparedCorpusData(corpus_id=corpus_id, docs=docs)
