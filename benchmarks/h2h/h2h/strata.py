"""Strata tagging by code (SPEC 4.2; A3: real token counts, not the proxy).

- ``single``: evidence lies within one 256-token reference chunk.
- ``straddle``: evidence crosses a reference-chunk boundary (fixed 256
  tokens, no overlap) or, for PDFs, a page break.
- ``multi-paragraph``: the evidence spans a paragraph break.
- ``distractor``: the item carries ``distractor_values``.
- ``table``/``list``: parser-typed location, tagged where items are available.
"""

from __future__ import annotations

from collections.abc import Sequence

from h2h.tokens import get_encoding

REFERENCE_CHUNK_TOKENS = 256


def reference_boundaries(doc_text: str, chunk_tokens: int = REFERENCE_CHUNK_TOKENS) -> list[int]:
    """Byte offsets of the fixed-size reference-chunk boundaries in ``doc_text``."""
    enc = get_encoding()
    tokens = enc.encode(doc_text, disallowed_special=())
    token_bytes = enc.decode_tokens_bytes(tokens)
    boundaries = []
    offset = 0
    for i, chunk in enumerate(token_bytes):
        offset += len(chunk)
        if (i + 1) % chunk_tokens == 0:
            boundaries.append(offset)
    return boundaries


def tag_strata(
    evidence_text: str,
    doc_text: str,
    *,
    evidence_pages: Sequence[int] | None = None,
    distractor_values: Sequence[str] = (),
) -> list[str]:
    """Code-assigned strata for one evidence span in its source document.

    Positional tags need the evidence to be locatable verbatim in
    ``doc_text`` (the validator enforces verbatim presence separately);
    unlocatable evidence gets only the position-free tags.
    """
    tags: list[str] = []
    start = doc_text.find(evidence_text)
    if start >= 0:
        start_byte = len(doc_text[:start].encode("utf-8"))
        end_byte = start_byte + len(evidence_text.encode("utf-8"))
        crossed = any(start_byte < b < end_byte for b in reference_boundaries(doc_text))
        tags.append("straddle" if crossed else "single")
        if "\n\n" in evidence_text:
            tags.append("multi-paragraph")
    if evidence_pages is not None and len(set(evidence_pages)) > 1:
        if "straddle" not in tags:
            tags.append("straddle")
        tags.append("page-break")
    if distractor_values:
        tags.append("distractor")
    return tags
