"""Experiment runner (T11): one arm-agnostic loop produces every results
table — E1/E2 (headline containment), E3 (matched input), E8 (replication
embedder), E9 (out of the box) are all parameterizations of ``run_flows``.

Outputs per run directory:

- ``records.jsonl``: one row per query x arm x budget (every metric M1-M7,
  plus the overflow flag — overflow is the arm's failure, SPEC 3.1),
- ``contexts.jsonl``: the exact contexts (feeds E5 generation; sha-tracked),
- ``summary.json``: per arm x budget aggregates and per-stratum containment.

No arm-specific branches: everything flows through the ``Arm`` protocol,
``enforce_budget`` and ``metrics.score_query``.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from h2h.arms import make_arm
from h2h.corpora import PreparedCorpusData, PreparedDoc, prepare_input
from h2h.gold import GoldItem
from h2h.metrics import score_query
from h2h.packing import enforce_budget
from h2h.types import ArmResult, Embedder
from supachunk import ItemType, ParserItem


@dataclass
class RunConfig:
    arms: Mapping[str, Mapping[str, Any]]  # arm_id -> params ({} = vendor defaults, E9)
    budgets: Sequence[int]
    label: str = "run"


@dataclass
class QueryRecord:
    query_id: str
    corpus: str
    doc_id: str
    arm: str
    budget: int
    strict: bool
    strict_lenient: bool
    soft: bool
    tokens: int
    overflowed: bool
    assembly_loss: bool
    retrieval_miss: bool
    distractor_exposed: bool
    page_attr_hits: int | None
    page_attr_scored: int | None
    page_attr_pages: int | None  # total pages across scored passages (width guard)
    strata: list[str] = field(default_factory=list)


def run_flows(
    corpora: Sequence[PreparedCorpusData],
    gold: Sequence[GoldItem],
    embedder: Embedder,
    config: RunConfig,
    out_dir: Path,
) -> dict[str, Any]:
    """Build every arm on every corpus, retrieve every query at every budget,
    score, and write records/contexts/summary. Returns the summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    gold_by_corpus: dict[str, list[GoldItem]] = {}
    for item in gold:
        gold_by_corpus.setdefault(item.corpus, []).append(item)

    records: list[QueryRecord] = []
    contexts: list[dict[str, Any]] = []
    timings: dict[str, float] = {}
    for arm_id, params in config.arms.items():
        started = time.monotonic()
        for corpus in corpora:
            items = gold_by_corpus.get(corpus.corpus_id, [])
            if not items:
                continue
            arm = make_arm(arm_id)
            arm.build(corpus, embedder, dict(params))
            for budget in config.budgets:
                for item in items:
                    result = arm.retrieve(item.query, budget)
                    context, overflowed = enforce_budget(result.context, budget)
                    if overflowed:  # the cut context is what gets scored
                        result = ArmResult(
                            context, result.passages, result.retrieved, result.timings
                        )
                    score = score_query(item, result)
                    attr = score.page_attribution
                    records.append(
                        QueryRecord(
                            query_id=item.id,
                            corpus=corpus.corpus_id,
                            doc_id=item.doc_id,
                            arm=arm_id,
                            budget=budget,
                            strict=score.strict,
                            strict_lenient=score.strict_lenient,
                            soft=score.soft,
                            tokens=score.tokens,
                            overflowed=overflowed,
                            assembly_loss=score.assembly_loss,
                            retrieval_miss=score.retrieval_miss,
                            distractor_exposed=score.distractor_exposed,
                            page_attr_hits=attr[0] if attr else None,
                            page_attr_scored=attr[1] if attr else None,
                            page_attr_pages=attr[2] if attr else None,
                            strata=list(item.strata),
                        )
                    )
                    contexts.append(
                        {
                            "query_id": item.id,
                            "arm": arm_id,
                            "budget": budget,
                            "context": context,
                            "context_sha": hashlib.sha256(context.encode()).hexdigest(),
                        }
                    )
        timings[arm_id] = time.monotonic() - started

    (out_dir / "records.jsonl").write_text(
        "".join(json.dumps(asdict(r)) + "\n" for r in records), encoding="utf-8"
    )
    (out_dir / "contexts.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in contexts), encoding="utf-8"
    )
    summary = summarize(records, timings=timings, label=config.label)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def summarize(
    records: Sequence[QueryRecord], *, timings: Mapping[str, float] = {}, label: str = "run"
) -> dict[str, Any]:
    by_key: dict[tuple[str, int], list[QueryRecord]] = {}
    for record in records:
        by_key.setdefault((record.arm, record.budget), []).append(record)
    arms: dict[str, dict[str, Any]] = {}
    for (arm_id, budget), rows in sorted(by_key.items()):
        n = len(rows)
        strata: dict[str, list[QueryRecord]] = {}
        for row in rows:
            for stratum in row.strata or ["(untagged)"]:
                strata.setdefault(stratum, []).append(row)
        arms.setdefault(arm_id, {})[str(budget)] = {
            "n": n,
            "containment": sum(r.strict for r in rows) / n,
            "containment_lenient": sum(r.strict_lenient for r in rows) / n,
            "soft_coverage": sum(r.soft for r in rows) / n,
            "mean_tokens": sum(r.tokens for r in rows) / n,
            "overflows": sum(r.overflowed for r in rows),
            "assembly_losses": sum(r.assembly_loss for r in rows),
            "retrieval_misses": sum(r.retrieval_miss for r in rows),
            "per_stratum_containment": {
                s: sum(r.strict for r in rows_s) / len(rows_s)
                for s, rows_s in sorted(strata.items())
            },
        }
    return {"label": label, "arms": arms, "build_and_query_seconds": dict(timings)}


# --- E3: matched-input corpora (condition A) ---


def matched_input_corpus(corpus: PreparedCorpusData) -> PreparedCorpusData:
    """Condition A: every arm gets identical cleaned per-page text from the
    shared ``prepare_input`` — isolates assembly from parsing (SPEC 3.2)."""
    docs = []
    for doc in corpus:
        pages = prepare_input(doc)
        page_texts = [text for _, text in pages]
        items = tuple(
            ParserItem(text, item_type=ItemType.PARAGRAPH, page_index=page) for page, text in pages
        )
        docs.append(
            PreparedDoc(
                doc_id=doc.doc_id,
                raw_text="\n".join(page_texts),
                items=items,
                raw_pages=tuple(page_texts),
                source_path=doc.source_path,
            )
        )
    return PreparedCorpusData(corpus_id=f"{corpus.corpus_id}-matched", docs=tuple(docs))


# --- E6: edit stability (M10) ---


EDIT_PARAGRAPH = "A newly inserted maintenance notice applies from the next revision onward."


def edited_corpus(corpus: PreparedCorpusData, position: str) -> PreparedCorpusData:
    """Deterministic edit: insert one paragraph at the top, middle or end of
    every document (SPEC M10 asks for >= 20 documents across positions).

    The raw-text insertion point is aligned to the *item* insertion point
    (the middle item's text located in raw_text), so item-based and raw-text
    arms see the edit at the same place (review fix)."""
    docs = []
    for doc in corpus:
        items = list(doc.items)
        index = {"top": 0, "middle": len(items) // 2, "end": len(items)}[position]
        new_item = ParserItem(EDIT_PARAGRAPH, item_type=ItemType.PARAGRAPH)
        items.insert(index, new_item)
        raw_text = _insert_aligned(doc.raw_text, doc.items, position)
        docs.append(
            PreparedDoc(
                doc_id=doc.doc_id,
                raw_text=raw_text,
                items=tuple(items),
                raw_pages=doc.raw_pages,
                source_path=doc.source_path,
            )
        )
    return PreparedCorpusData(corpus_id=f"{corpus.corpus_id}-edit-{position}", docs=tuple(docs))


def _insert_aligned(raw_text: str, items: Sequence[ParserItem], position: str) -> str:
    if position == "top":
        return EDIT_PARAGRAPH + "\n\n" + raw_text
    if position == "end":
        return raw_text + "\n\n" + EDIT_PARAGRAPH
    # middle: before the raw-text occurrence of the middle item's text
    middle_item = items[len(items) // 2]
    anchor = middle_item.text[:60]
    offset = raw_text.find(anchor)
    if offset < 0:
        paragraphs = raw_text.split("\n\n")
        paragraphs.insert(len(paragraphs) // 2, EDIT_PARAGRAPH)
        return "\n\n".join(paragraphs)
    return raw_text[:offset] + EDIT_PARAGRAPH + "\n\n" + raw_text[offset:]


def reembed_fraction(
    arm_id: str,
    params: Mapping[str, Any],
    corpus: PreparedCorpusData,
    edited: PreparedCorpusData,
    make_embedder: Any,
) -> dict[str, float | None]:
    """M10: fraction of embedded texts that are new after the edit.

    - ``content_hash``: the edited build's cache-miss rate against a cache
      populated by the original build — what a content-addressed store
      re-embeds. Works for every arm because all embedding goes through the
      shared ``CachedEmbedder`` (parity item 1).
    - ``native``: units whose (doc, locator) position holds different text,
      plus new positions — what positional identity re-embeds. ``None`` for
      arms that do not expose their units.
    """
    from h2h.embed import CachedEmbedder

    embedder: CachedEmbedder = make_embedder()
    before = make_arm(arm_id)
    before.build(corpus, embedder, dict(params))
    embedder.hits = embedder.misses = 0
    after = make_arm(arm_id)
    after.build(edited, embedder, dict(params))
    total = embedder.hits + embedder.misses
    content_hash = embedder.misses / total if total else 0.0

    native: float | None = None
    keys_fn_before = getattr(before, "native_unit_keys", None)
    keys_fn_after = getattr(after, "native_unit_keys", None)
    if keys_fn_before is not None and keys_fn_after is not None:
        by_key = dict(keys_fn_before())
        after_keys = keys_fn_after()
        if after_keys:
            changed = sum(1 for key, text in after_keys if by_key.get(key) != text)
            native = changed / len(after_keys)
    return {"content_hash": content_hash, "native": native, "units": float(total)}
