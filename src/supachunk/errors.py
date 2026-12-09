"""Exception types raised by supachunk."""

from __future__ import annotations

__all__ = [
    "SupachunkError",
    "AlignmentError",
    "CanonicalHashMismatchError",
    "DocumentNotFoundError",
    "PayloadError",
]


class SupachunkError(Exception):
    """Base class for all supachunk errors."""


class AlignmentError(SupachunkError):
    """A splitter chunk could not be aligned to a span in canonical text.

    Raised when exact matching fails and the fuzzy fallback cannot produce an
    alignment above the configured confidence threshold (spec section 7,
    "Splitter adapters").
    """


class CanonicalHashMismatchError(SupachunkError):
    """A chunk's ``canonical_hash`` does not match the stored document.

    Raised by :func:`supachunk.stitch.stitch` on resolve (spec section 7,
    "Hash check on resolve").
    """


class DocumentNotFoundError(SupachunkError):
    """The document store has no entry for the requested key."""


class PayloadError(SupachunkError):
    """A payload dict is missing required fields or has invalid values."""
