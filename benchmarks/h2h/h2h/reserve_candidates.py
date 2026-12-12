"""RESERVE-split candidates (SPEC: >= 80 sealed items held for revision r2).

Prose: sentences sampled from the normalized corpora under the prep rules
(A4: 10-45 words, sentence-terminated, no leading anaphora or deictic
phrases, a specific marker, unique 8-gram), excluding any evidence text
already drafted for TEST. PDF: additional single-page candidates from the
selected in-house PDFs (deeper page cap), excluding drafted ids.

Usage (from benchmarks/h2h):
    python -m h2h.reserve_candidates ../data/prose_prep ../data/pdf_inhouse/out gold OUT_DIR
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

H2H_ROOT = Path(__file__).resolve().parent.parent
if str(H2H_ROOT) not in sys.path:
    sys.path.insert(0, str(H2H_ROOT))

from h2h.gold import load_gold  # noqa: E402

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_ANAPHORA = re.compile(r"^(This|It|These|Those|They|However|Also|But|And|So|Then|Thus|Instead)\b")
_DEICTIC = re.compile(
    r"\b(above|below|following|preceding|previous section|next section|this page|this section)\b",
    re.IGNORECASE,
)
_MARKER = re.compile(r"\d|`[^`]+`|\b[a-z]+[A-Z]\w*|\w+-\w+")
_WORDS = re.compile(r"[0-9A-Za-z]+")

RESERVE_SEED = 11
PER_PROSE_CORPUS = 35
PDF_PAGE_CAP = 6


def _eight_grams(text: str) -> set[tuple[str, ...]]:
    words = [w.lower() for w in _WORDS.findall(text)]
    return {tuple(words[i : i + 8]) for i in range(len(words) - 7)}


def prose_reserve_candidates(
    normalized_docs: Path, corpus_id: str, used_evidence: set[str], *, count: int
) -> list[dict[str, Any]]:
    docs: dict[str, str] = {}
    for line in normalized_docs.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            docs[row["doc_id"]] = row["text"]
    gram_counts: dict[tuple[str, ...], int] = {}
    sentences_by_doc: dict[str, list[str]] = {}
    for doc_id, text in docs.items():
        sentences = [s.strip() for s in _SENTENCE.split(" ".join(text.split()))]
        sentences_by_doc[doc_id] = sentences
        for sentence in sentences:
            for gram in _eight_grams(sentence):
                gram_counts[gram] = gram_counts.get(gram, 0) + 1

    pool: list[dict[str, Any]] = []
    for doc_id, sentences in sorted(sentences_by_doc.items()):
        for i, sentence in enumerate(sentences):
            words = sentence.split()
            if not (10 <= len(words) <= 45) or not sentence.endswith((".", "!", "?")):
                continue
            if _ANAPHORA.match(sentence) or _DEICTIC.search(sentence):
                continue
            if not _MARKER.search(sentence):
                continue
            grams = _eight_grams(sentence)
            if not grams or any(gram_counts[g] > 1 for g in grams):
                continue
            if sentence in used_evidence:
                continue
            pool.append(
                {
                    "corpus": corpus_id,
                    "doc_id": doc_id,
                    "evidence": sentence,
                    "context_prev": sentences[i - 1] if i > 0 else "",
                    "context_next": sentences[i + 1] if i + 1 < len(sentences) else "",
                    "strata": [],
                    "distractor_value_hints": [],
                    "id": hashlib.sha1((doc_id + sentence).encode()).hexdigest()[:10],
                }
            )
    rng = random.Random(RESERVE_SEED)
    rng.shuffle(pool)
    by_doc: dict[str, int] = {}
    picked = []
    for candidate in pool:  # cap 2 per doc, spread wide
        if by_doc.get(candidate["doc_id"], 0) >= 2:
            continue
        picked.append(candidate)
        by_doc[candidate["doc_id"]] = by_doc.get(candidate["doc_id"], 0) + 1
        if len(picked) >= count:
            break
    return picked


def pdf_reserve_candidates(
    page_texts_file: Path, used_ids: set[str], *, cap: int = PDF_PAGE_CAP
) -> list[dict[str, Any]]:
    from h2h.pdf_candidates import load_page_texts, single_page_candidates

    page_texts = load_page_texts(page_texts_file)
    out = []
    for doc_id, pages in sorted(page_texts.items()):
        for candidate in single_page_candidates(doc_id, pages, cap=cap):
            if candidate["id"] not in used_ids:
                out.append(candidate)
    return out


def used_from_drafts(gold_dir: Path, names: Iterable[str]) -> tuple[set[str], set[str]]:
    evidence: set[str] = set()
    ids: set[str] = set()
    for name in names:
        path = gold_dir / name
        if not path.exists():
            continue
        for item in load_gold(path):
            evidence.add(item.evidence[0].text)
            ids.add(item.id.rsplit("-", 1)[-1])
    return evidence, ids


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="h2h.reserve_candidates", description=__doc__)
    parser.add_argument("prose_prep_dir")
    parser.add_argument("pdf_out_dir")
    parser.add_argument("gold_dir")
    parser.add_argument("out_dir")
    args = parser.parse_args(argv)
    prose_prep = Path(args.prose_prep_dir)
    gold_dir = Path(args.gold_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    used_evidence, used_ids = used_from_drafts(
        gold_dir,
        [
            "test-prose-a.draft.jsonl",
            "test-prose-b.draft.jsonl",
            "test-pdf-inhouse.draft.jsonl",
        ],
    )
    total = 0
    for cid in ("test-prose-a", "test-prose-b"):
        picked = prose_reserve_candidates(
            prose_prep / f"normalized_docs_{cid}.jsonl",
            cid,
            used_evidence,
            count=PER_PROSE_CORPUS,
        )
        with (out_dir / f"reserve_candidates_{cid}.jsonl").open("w", encoding="utf-8") as f:
            for c in picked:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        print(f"{cid}: {len(picked)} reserve candidates")
        total += len(picked)
    pdf = pdf_reserve_candidates(Path(args.pdf_out_dir) / "page_texts.jsonl", used_ids)
    with (out_dir / "reserve_candidates_test-pdf-inhouse.jsonl").open("w", encoding="utf-8") as f:
        for c in pdf:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"test-pdf-inhouse: {len(pdf)} reserve candidates; total {total + len(pdf)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
