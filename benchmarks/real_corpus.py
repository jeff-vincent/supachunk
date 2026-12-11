"""Real-corpus loading: markdown files -> ParserItems + gold-evidence queries.

The corpus is real documentation (FastAPI docs, MIT license), pinned to a
fixed upstream ref by ``download_real_corpus.py`` so gold evidence quotes
cannot drift. Gold queries live in ``real_gold.jsonl``: natural questions
whose answers are verbatim substrings of the source documents.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from corpus import BenchDoc, BenchQuery

from supachunk import ItemType, ParserItem

DATA_DIR = Path(__file__).parent / "data" / "real"
GOLD_FILE = Path(__file__).parent / "real_gold.jsonl"

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE = re.compile(r"^(```|////|///)")


def parse_markdown(doc_id: str, text: str) -> BenchDoc:
    """Markdown -> typed items: headings carry a section path; fenced code
    and admonition blocks become single TABLE items; paragraphs split on
    blank lines. Real markdown has no pages, so page metadata stays unset."""
    items: list[ParserItem] = []
    section: list[str] = []
    paragraph: list[str] = []
    fence_depth = 0

    def flush(item_type: ItemType = ItemType.PARAGRAPH) -> None:
        nonlocal paragraph
        if paragraph:
            items.append(
                ParserItem("\n".join(paragraph), item_type=item_type, section_path=tuple(section))
            )
            paragraph = []

    for line in text.splitlines():
        if fence_depth == 0:
            heading = _HEADING.match(line)
            if heading is not None:
                flush()
                level = len(heading.group(1))
                del section[level - 1 :]
                section.append(heading.group(2).strip())
                items.append(
                    ParserItem(
                        heading.group(2).strip(),
                        item_type=ItemType.HEADING,
                        section_path=tuple(section),
                    )
                )
                continue
        if _FENCE.match(line.strip()):
            if fence_depth == 0:
                flush()
                fence_depth = 1
            else:
                fence_depth = 0
                paragraph.append(line)
                flush(ItemType.TABLE)
                continue
        if not line.strip() and fence_depth == 0:
            flush()
        else:
            paragraph.append(line)
    flush()
    return BenchDoc(doc_id=doc_id, product=doc_id, items=items, raw_pages=[text])


def load_markdown_corpus(
    data_dir: Path, gold_file: Path, category: str
) -> tuple[list[BenchDoc], list[BenchQuery]]:
    """Load a downloaded markdown corpus plus its committed gold queries."""
    files = sorted(data_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"no corpus in {data_dir}; run the matching download script")
    docs = [parse_markdown(path.stem, path.read_text(encoding="utf-8")) for path in files]
    queries = []
    for line in gold_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        queries.append(
            BenchQuery(
                text=raw["query"],
                doc_id=raw["doc_id"],
                category=category,
                required_phrases=tuple(raw["required_phrases"]),
            )
        )
    return docs, queries


def load_real_corpus() -> tuple[list[BenchDoc], list[BenchQuery]]:
    """Load downloaded markdown + committed gold queries. Raises FileNotFoundError
    when the corpus has not been downloaded (tests skip on that)."""
    return load_markdown_corpus(DATA_DIR, GOLD_FILE, "real")
