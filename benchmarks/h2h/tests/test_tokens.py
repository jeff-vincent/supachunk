"""T1 acceptance: golden token counts for the shared tokenizer (offline)."""

from __future__ import annotations

from h2h.tokens import count_tokens

# Computed once with tiktoken cl100k_base and frozen; a changed tiktoken pin
# that alters any of these changes every budget in the harness.
GOLDEN = [
    ("", 0),
    ("supachunk", 3),
    ("The quick brown fox jumps over the lazy dog.", 10),
    ("[doc · p.3 · §2. Specifications]", 12),
    ("Seal replacement starts by isolating the supply line.\n\n[…]\n\nTorque is 41 N·m.", 22),
    ("naïve café — ﬁnancial 2021–2022 10-K filings", 19),
]


def test_golden_token_counts() -> None:
    for text, expected in GOLDEN:
        assert count_tokens(text) == expected, repr(text)


def test_special_token_text_is_counted_as_plain_text() -> None:
    # Document text may legitimately contain special-token strings.
    assert count_tokens("<|endoftext|>") > 0
