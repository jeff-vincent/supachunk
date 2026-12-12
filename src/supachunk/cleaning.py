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
import warnings
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, Protocol

if TYPE_CHECKING:
    from supachunk.canonical import ParserItem

__all__ = [
    "Cleaner",
    "CleaningProfile",
    "CleaningReport",
    "DehyphenationMode",
    "HyphenationVocabulary",
    "build_hyphenation_vocabulary",
    "default_cleaner",
]

DehyphenationMode = Literal["off", "conservative", "aggressive"]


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

    ``dehyphenate`` modes (H2H addendum A1 — in a FinanceBench audit ~75% of
    end-of-line hyphens were genuine, so unconditional joining corrupts text):

    - ``"conservative"`` (default): at a line-break hyphen between alphabetic
      fragments, join without the hyphen only when the joined word is attested
      in the document vocabulary (an occurrence this join did not produce) or
      in ``dehyphenation_wordlist``, *and* the hyphenated form is not attested
      inside a line elsewhere. All other cases — including ambiguous, unknown
      and non-alphabetic contexts like ``2021-\\n2022`` — keep the hyphen and
      remove only the line break.
    - ``"aggressive"``: the pre-0.2 behavior — every line-break hyphen joins.
    - ``"off"``: line-break hyphens are left for whitespace collapsing.
    """

    # Conservative, deterministic defaults:
    unicode_normalize: bool = True
    strip_control_and_zero_width: bool = True
    collapse_whitespace: bool = True
    remove_cid_artifacts: bool = True
    dehyphenate: DehyphenationMode = "conservative"
    dehyphenation_wordlist: frozenset[str] = frozenset()
    drop_parser_typed_furniture: bool = True  # page header / footer / page number items

    # Opt-in inference rules, off by default (spec: "opt-in profiles"):
    detect_repeated_headers_footers: bool = False
    detect_toc: bool = False
    detect_boilerplate: bool = False

    # Deprecated: use ``dehyphenate`` (True -> "aggressive", False -> "off").
    dehyphenate_line_breaks: bool | None = None

    def __post_init__(self) -> None:
        if self.dehyphenate not in ("off", "conservative", "aggressive"):
            raise ValueError(f"invalid dehyphenate mode: {self.dehyphenate!r}")


def _dehyphenation_mode(profile: CleaningProfile, *, warn: bool = True) -> DehyphenationMode:
    if profile.dehyphenate_line_breaks is not None:
        if warn:
            warnings.warn(
                "CleaningProfile.dehyphenate_line_breaks is deprecated; use "
                'dehyphenate="aggressive" (True) or dehyphenate="off" (False)',
                DeprecationWarning,
                stacklevel=3,
            )
        return "aggressive" if profile.dehyphenate_line_breaks else "off"
    return profile.dehyphenate


@dataclass(frozen=True, slots=True)
class HyphenationVocabulary:
    """Attestation sets for conservative dehyphenation (lowercase keys).

    ``joined_words``: every alphabetic word that occurs within a single line,
    so an occurrence cannot have been produced by joining a line break.
    ``inline_hyphenated``: every ``x-y`` pair whose hyphen sits inside a line.
    """

    joined_words: frozenset[str]
    inline_hyphenated: frozenset[str]


_WORD_RUN = re.compile(r"[^\W\d_]+")
# Word boundary + lookahead so overlapping pairs in "state-of-the-art" all count.
_INLINE_HYPHEN_PAIR = re.compile(r"\b(?=([^\W\d_]+)-([^\W\d_]+))")


def build_hyphenation_vocabulary(texts: Iterable[str]) -> HyphenationVocabulary:
    """Scan raw (pre-cleaning) texts into a :class:`HyphenationVocabulary`.

    :func:`supachunk.canonical.build_canonical` calls this over all items of a
    document; pass a corpus-wide vocabulary to :func:`default_cleaner` to share
    attestations across documents.
    """
    joined: set[str] = set()
    inline: set[str] = set()
    for text in texts:
        for line in text.lower().splitlines():
            joined.update(_WORD_RUN.findall(line))
            for m in _INLINE_HYPHEN_PAIR.finditer(line):
                inline.add(f"{m.group(1)}-{m.group(2)}")
    return HyphenationVocabulary(frozenset(joined), frozenset(inline))


_CID_ARTIFACT = re.compile(r"\(cid:\d+\)")
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_LINE_BREAK_HYPHEN = re.compile(r"(?<=\w)-[ \t]*\n[ \t]*(?=\w)")
_LINE_BREAK_HYPHEN_WORDS = re.compile(r"([^\W\d_]+)-[ \t]*\n[ \t]*([^\W\d_]+)")
_WHITESPACE_RUN = re.compile(r"\s+")
# A ToC line: text, dot leaders, then a page number.
_TOC_LINE = re.compile(r"\.{3,}\s*\d+\s*$", re.MULTILINE)
_BOILERPLATE = re.compile(
    r"(copyright|©|\(c\)\s*\d{4}|all rights reserved)",
    re.IGNORECASE,
)


def _strip_control(text: str) -> str:
    return "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch) != "Cc")


def _dehyphenate_conservative(
    text: str,
    vocabulary: HyphenationVocabulary | None,
    wordlist: frozenset[str],
    report: CleaningReport,
) -> str:
    def repl(m: re.Match[str]) -> str:
        prefix, suffix = m.group(1), m.group(2)
        joined_key = (prefix + suffix).lower()
        hyphenated_key = f"{prefix.lower()}-{suffix.lower()}"
        attested_joined = joined_key in wordlist or (
            vocabulary is not None and joined_key in vocabulary.joined_words
        )
        attested_hyphenated = (
            vocabulary is not None and hyphenated_key in vocabulary.inline_hyphenated
        )
        if attested_joined and not attested_hyphenated:
            report.record("dehyphenation.joined")
            return prefix + suffix
        report.record("dehyphenation.kept")
        return f"{prefix}-{suffix}"

    # To fixpoint: chained breaks ("semi-\nannual-\nreport") need a second pass
    # because one match consumes the shared middle fragment.
    while True:
        updated = _LINE_BREAK_HYPHEN_WORDS.sub(repl, text)
        if updated == text:
            break
        text = updated
    # Non-alphabetic contexts ("2021-\n2022"): keep the hyphen, drop the break.
    text, n = _LINE_BREAK_HYPHEN.subn("-", text)
    report.record("dehyphenation.kept", n)
    return text


def default_cleaner(
    profile: CleaningProfile | None = None,
    *,
    vocabulary: HyphenationVocabulary | None = None,
) -> Cleaner:
    """Build the built-in cleaning callable for ``profile`` (default profile if None).

    Guarantees (spec section 10): idempotent, and never removes items the
    parser typed as body text (opt-in inference rules excepted, and even those
    never fire on parser-typed headings).

    ``vocabulary`` feeds conservative dehyphenation;
    :func:`supachunk.canonical.build_canonical` supplies the document's own
    vocabulary automatically. Without one, conservative mode never joins — it
    only removes the line break and keeps the hyphen.

    Note: ``detect_repeated_headers_footers`` needs cross-item frequency and is
    applied by :func:`supachunk.canonical.build_canonical`, not per item here.
    """
    active = profile if profile is not None else CleaningProfile()
    dehyphenate = _dehyphenation_mode(active)
    wordlist = frozenset(w.lower() for w in active.dehyphenation_wordlist)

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

        if dehyphenate == "aggressive":
            text, n = _LINE_BREAK_HYPHEN.subn("", text)
            report.record("dehyphenation.joined", n)
        elif dehyphenate == "conservative":
            text = _dehyphenate_conservative(text, vocabulary, wordlist, report)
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
