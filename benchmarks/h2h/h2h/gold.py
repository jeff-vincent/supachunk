"""Gold schema, validators and sealing (SPEC sections 4.1, 4.3; T3).

Test items without ``reviewed: true`` are invalid. After review,
``gold/SEALED.json`` records the sha256 of every test gold file; gold files
are immutable from that point and ``run.py test`` refuses hash mismatches.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from h2h.corpora import bench_module

VALID_SPLITS = ("dev", "test", "reserve")
MAX_ANSWER_WORDS = 25
LEAKAGE_NGRAM = 6

__all__ = [
    "Evidence",
    "GoldItem",
    "duplicate_evidence_ids",
    "load_gold",
    "save_gold",
    "seal_gold",
    "validate_item",
    "verify_sealed",
]


@dataclass(frozen=True)
class Evidence:
    doc_id: str
    text: str
    page: int | None = None  # zero-indexed


@dataclass
class GoldItem:
    id: str
    corpus: str
    doc_id: str
    query: str
    answer: str
    evidence: list[Evidence]
    any_of: bool = False
    strata: list[str] = field(default_factory=list)
    distractor_values: list[str] = field(default_factory=list)
    split: str = "test"
    author: str = "llm+human"
    reviewed: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: Mapping[str, Any]) -> GoldItem:
        return cls(
            id=raw["id"],
            corpus=raw["corpus"],
            doc_id=raw["doc_id"],
            query=raw["query"],
            answer=raw["answer"],
            evidence=[
                Evidence(doc_id=e["doc_id"], text=e["text"], page=e.get("page"))
                for e in raw["evidence"]
            ],
            any_of=bool(raw.get("any_of", False)),
            strata=list(raw.get("strata", [])),
            distractor_values=list(raw.get("distractor_values", [])),
            split=raw.get("split", "test"),
            author=raw.get("author", "llm+human"),
            reviewed=bool(raw.get("reviewed", False)),
        )


def load_gold(path: Path) -> list[GoldItem]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            items.append(GoldItem.from_json(json.loads(line)))
    return items


def save_gold(path: Path, items: Sequence[GoldItem]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(i.to_json(), ensure_ascii=False) + "\n" for i in items),
        encoding="utf-8",
    )


_WORDS = re.compile(r"[0-9A-Za-z]+")


def _word_ngrams(text: str, n: int) -> set[tuple[str, ...]]:
    words = [w.lower() for w in _WORDS.findall(text)]
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def validate_item(
    item: GoldItem, doc_texts: Mapping[str, str], *, require_reviewed: bool = False
) -> list[str]:
    """Validation errors for one item (SPEC 4.3.3); empty list means valid.

    ``doc_texts`` maps doc_id to the source text evidence must appear in
    verbatim (folded with ``scoring.fold``).
    """
    fold = bench_module("scoring").fold
    errors: list[str] = []
    if item.split not in VALID_SPLITS:
        errors.append(f"invalid split {item.split!r}")
    if require_reviewed and item.split == "test" and not item.reviewed:
        errors.append("test item lacks reviewed: true")
    if not item.evidence:
        errors.append("no evidence entries")
    if len(_WORDS.findall(item.answer)) > MAX_ANSWER_WORDS:
        errors.append(f"answer longer than {MAX_ANSWER_WORDS} words")
    for n, evidence in enumerate(item.evidence):
        source = doc_texts.get(evidence.doc_id)
        if source is None:
            errors.append(f"evidence[{n}]: unknown doc_id {evidence.doc_id!r}")
        elif fold(evidence.text) not in fold(source):
            errors.append(f"evidence[{n}]: not found verbatim (folded) in {evidence.doc_id!r}")
        query_grams = _word_ngrams(item.query, LEAKAGE_NGRAM)
        if query_grams & _word_ngrams(evidence.text, LEAKAGE_NGRAM):
            errors.append(f"evidence[{n}]: query shares a {LEAKAGE_NGRAM}-gram with the evidence")
    return errors


def duplicate_evidence_ids(items: Sequence[GoldItem], doc_texts: Mapping[str, str]) -> list[str]:
    """Ids whose evidence occurs more than once in its corpus (folded) without
    ``any_of`` — flagged so they can be converted (SPEC 4.3.3)."""
    fold = bench_module("scoring").fold
    folded_docs = {doc_id: fold(text) for doc_id, text in doc_texts.items()}
    flagged = []
    for item in items:
        if item.any_of:
            continue
        for evidence in item.evidence:
            needle = fold(evidence.text)
            occurrences = sum(text.count(needle) for text in folded_docs.values())
            if occurrences > 1:
                flagged.append(item.id)
                break
    return flagged


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_gold(gold_dir: Path, *, files: Sequence[str] | None = None) -> Path:
    """Write ``SEALED.json`` with the sha256 of every gold file (SPEC 4.3.4)."""
    names = sorted(files if files is not None else [p.name for p in gold_dir.glob("*.jsonl")])
    sealed = {name: _sha256_file(gold_dir / name) for name in names}
    out = gold_dir / "SEALED.json"
    out.write_text(json.dumps(sealed, indent=2) + "\n", encoding="utf-8")
    return out


def verify_sealed(gold_dir: Path) -> list[str]:
    """Mismatches between SEALED.json and the files on disk; empty means intact."""
    sealed_path = gold_dir / "SEALED.json"
    if not sealed_path.exists():
        return ["SEALED.json missing"]
    sealed = json.loads(sealed_path.read_text(encoding="utf-8"))
    problems = []
    for name, digest in sealed.items():
        path = gold_dir / name
        if not path.exists():
            problems.append(f"{name}: sealed but missing")
        elif _sha256_file(path) != digest:
            problems.append(f"{name}: hash mismatch (gold files are immutable after sealing)")
    return problems
