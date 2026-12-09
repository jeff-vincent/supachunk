"""Item cleaning: conservative default cleaner, opt-in profiles, cleaning report.

Spec section 7 (P0, "Canonical text builder"): cleaning runs per item *before*
concatenation, so spans never need remapping. The default cleaner is conservative
and deterministic. Rules that infer removals without parser types (repeated
header/footer frequency, ToC detection, boilerplate patterns) are opt-in
profiles, off by default. External tools (e.g. TextPraline) plug in through the
cleaning callable.
"""

from __future__ import annotations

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
        raise NotImplementedError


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


def default_cleaner(profile: CleaningProfile | None = None) -> Cleaner:
    """Build the built-in cleaning callable for ``profile`` (default profile if None).

    Guarantees (spec section 10): idempotent, and never removes items the
    parser typed as body text.
    """
    raise NotImplementedError
