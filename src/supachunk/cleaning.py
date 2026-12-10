"""Item cleaning: conservative default cleaner, opt-in profiles, cleaning report.

Spec section 7 (P0, "Canonical text builder"): cleaning runs per item *before*
concatenation, so spans never need remapping. The default cleaner is conservative
and deterministic. Rules that infer removals without parser types (repeated
header/footer frequency, ToC detection, boilerplate patterns) are opt-in
profiles, off by default. External tools (e.g. TextPraline) plug in through the
cleaning callable.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from supachunk.canonical import ParserItem

__all__ = [
    "Cleaner",
    "CleaningProfile",
    "CleaningReport",
    "default_cleaner",
]


class Cleaner(Protocol):
    """Per-item cleaning callable.

    Returns the cleaned text for the item, or ``None`` to drop the item
    entirely. Implementations record what they removed in ``report``.
    """

    def __call__(self, item: ParserItem, report: CleaningReport) -> str | None: ...


@dataclass(slots=True)
class CleaningReport:
    """Counts of removals per rule, accumulated across one document build."""

    removals_by_rule: dict[str, int] = field(default_factory=dict)

    def record(self, rule: str, count: int = 1) -> None:
        if count > 0:
            self.removals_by_rule[rule] = self.removals_by_rule.get(rule, 0) + count


@dataclass(frozen=True, slots=True)
class CleaningProfile:
    """Configuration for the built-in cleaner.

    The defaults mirror the spec's conservative rules. The inference-based
    rules are opt-in and off by default.
    """

    # Conservative, deterministic defaults (always safe):
    unicode_normalize: bool = True
    strip_control_and_zero_width: bool = True
    collapse_whitespace: bool = True
    remove_cid_artifacts: bool = True
    dehyphenate_line_breaks: bool = True
    drop_parser_typed_furniture: bool = True  # page header / footer / page number items

    # Opt-in inference rules, off by default (spec: "opt-in profiles"):
    detect_repeated_headers_footers: bool = False
    detect_toc: bool = False
    detect_boilerplate: bool = False


_CID_ARTIFACT = re.compile(r"\(cid:\d+\)")
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_LINE_BREAK_HYPHEN = re.compile(r"(?<=\w)-[ \t]*\n[ \t]*(?=\w)")
_WHITESPACE_RUN = re.compile(r"\s+")
# A ToC line: text, dot leaders, then a page number.
_TOC_LINE = re.compile(r"\.{3,}\s*\d+\s*$", re.MULTILINE)
_BOILERPLATE = re.compile(
    r"(copyright|©|\(c\)\s*\d{4}|all rights reserved)",
    re.IGNORECASE,
)


def _strip_control(text: str) -> str:
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")


def default_cleaner(profile: CleaningProfile | None = None) -> Cleaner:
    """Build the built-in cleaning callable for ``profile`` (default profile if None).

    Guarantees (spec section 10): idempotent, and never removes items the
    parser typed as body text (opt-in inference rules excepted, and even those
    never fire on parser-typed headings).

    Note: ``detect_repeated_headers_footers`` needs cross-item frequency and is
    applied by :func:`supachunk.canonical.build_canonical`, not per item here.
    """
    active = profile if profile is not None else CleaningProfile()

    def clean(item: ParserItem, report: CleaningReport) -> str | None:
        from supachunk.canonical import FURNITURE_ITEM_TYPES, ItemType

        if active.drop_parser_typed_furniture and item.item_type in FURNITURE_ITEM_TYPES:
            report.record(f"furniture.{item.item_type.value}")
            return None

        text = item.text
        if active.strip_control_and_zero_width:
            stripped = _ZERO_WIDTH.sub("", text)
            stripped = _strip_control(stripped)
            report.record("control_and_zero_width", 1 if stripped != text else 0)
            text = stripped
        if active.remove_cid_artifacts:
            # To fixpoint: removing one artifact can expose another.
            while True:
                text, n = _CID_ARTIFACT.subn("", text)
                report.record("cid_artifacts", n)
                if n == 0:
                    break

        if (
            active.detect_toc
            and item.item_type is not ItemType.HEADING
            and len(_TOC_LINE.findall(text)) >= 3
        ):
            report.record("profile.toc")
            return None
        if (
            active.detect_boilerplate
            and item.item_type is not ItemType.HEADING
            and len(text) <= 200
            and _BOILERPLATE.search(text)
        ):
            report.record("profile.boilerplate")
            return None

        if active.dehyphenate_line_breaks:
            text, n = _LINE_BREAK_HYPHEN.subn("", text)
            report.record("dehyphenation", n)
        if active.collapse_whitespace:
            text = _WHITESPACE_RUN.sub(" ", text).strip()
        if active.unicode_normalize:
            # Last, so removals above cannot leave a non-NFC residue behind.
            text = unicodedata.normalize("NFC", text)

        if not text:
            report.record("empty_after_cleaning")
            return None
        return text

    return clean
