"""Shared scoring helpers: parser-neutral text folding and the
straddle-aware retrieval-miss attribution rule (M6.1/M6.2).

Folding exists because parsers disagree about ligatures, Unicode forms and
line-break hyphenation (pypdf emits 'ﬁ' and 'trans- formations' where
Docling emits 'fi' and 'transformations'). Penalizing a flow for its
parser's encoding choices would be a metric artifact, so containment folds
both sides identically.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from supachunk import Span

_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
}

_HYPHEN_WRAP = re.compile(r"-\s+")
# Markdown inline markup: formatting, not content. Docling re-serializes
# markdown without backticks/emphasis, so containment must not hinge on them
# (same fairness class as pypdf's ligatures). Underscores stay: they are
# content in identifiers (snake_case).
_INLINE_MARKUP = re.compile(r"[`*]")

#: Flows whose retrieved units carry canonical-text spans.
SPAN_FLOWS = {"supachunk", "supachunk-sent", "supachunk+expand"}


def fold(text: str) -> str:
    """Parser-neutral normalization: ligatures, NFKC, line-break
    de-hyphenation, markdown inline-markup removal, whitespace collapse."""
    for src, dst in _LIGATURES.items():
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFKC", text)
    text = _HYPHEN_WRAP.sub("", text)
    text = _INLINE_MARKUP.sub("", text)
    return " ".join(text.split())


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge overlapping/adjacent inclusive [lo, hi] intervals."""
    merged: list[tuple[int, int]] = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def evidence_retrieved(flow_name: str, flow: Any, hits: list[dict[str, Any]], phrase: str) -> bool:
    """Straddle-aware retrieval rule: evidence counts as retrieved when it
    appears (folded) in one retrieved unit or in the merged text of adjacent
    retrieved units (consecutive seqs / touching spans)."""
    target = fold(phrase)
    if flow_name in SPAN_FLOWS:
        per_doc: dict[str, list[Span]] = {}
        for h in hits:
            per_doc.setdefault(h["doc_id"], []).append(Span(h["span_start"], h["span_end"]))
        for doc_id, spans in per_doc.items():
            text = flow.store.get(doc_id).text
            merged: list[Span] = []
            for span in sorted(spans):
                if merged and merged[-1].touches(span):
                    merged[-1] = merged[-1].union(span)
                else:
                    merged.append(span)
            if any(target in fold(s.slice(text)) for s in merged):
                return True
        return False
    per_doc_seqs: dict[str, dict[int, str]] = {}
    for h in hits:
        per_doc_seqs.setdefault(h["doc_id"], {})[h["seq"]] = h["text"]
    for seq_map in per_doc_seqs.values():
        for lo, hi in merge_intervals([(s, s) for s in seq_map]):
            joined = " ".join(seq_map[s] for s in range(lo, hi + 1))
            if target in fold(joined):
                return True
    return False
