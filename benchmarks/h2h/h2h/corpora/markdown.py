"""Markdown corpus loading (prose DEV/TEST sets).

Reuses the M6 markdown parser (headings -> section paths, fences -> single
items) for supachunk's typed items; ``raw_text`` is the file verbatim, which
is what vendor loaders ship to raw-text arms. Conditions A and B are
identical for Markdown (SPEC 3.2).
"""

from __future__ import annotations

from pathlib import Path

from h2h.corpora import PreparedCorpusData, PreparedDoc, bench_module


def load_markdown_corpus(
    corpus_id: str, root: Path, *, glob: str = "**/*.md", max_docs: int | None = None
) -> PreparedCorpusData:
    """Load every markdown file under ``root``; doc_id = relative path sans suffix."""
    real_corpus = bench_module("real_corpus")
    docs: list[PreparedDoc] = []
    for path in sorted(root.glob(glob)):
        if not path.is_file():
            continue
        doc_id = path.relative_to(root).with_suffix("").as_posix()
        text = path.read_text(encoding="utf-8")
        bench_doc = real_corpus.parse_markdown(doc_id, text)
        docs.append(
            PreparedDoc(
                doc_id=doc_id,
                raw_text=text,
                items=tuple(bench_doc.items),
                raw_pages=None,
                source_path=path,
            )
        )
        if max_docs is not None and len(docs) >= max_docs:
            break
    if not docs:
        raise FileNotFoundError(f"no markdown files under {root} matching {glob}")
    return PreparedCorpusData(corpus_id=corpus_id, docs=tuple(docs))
