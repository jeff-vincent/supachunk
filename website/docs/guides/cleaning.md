---
id: cleaning
title: Cleaning
sidebar_position: 2
---

# Cleaning

Extraction artifacts poison embeddings and prompts. supachunk cleans **per item, before
concatenation**, so the canonical text — the only text that ever gets offsets — is
already clean, and spans never need remapping.

## The default cleaner

Conservative and deterministic. Always on, always safe. Rules apply in a fixed
order — control/zero-width removal, `(cid:NNN)` removal (to fixpoint),
de-hyphenation, whitespace collapsing, Unicode NFC last — chosen so no rule can
re-create input for an earlier one (see
[Design decisions](../design-decisions.md#cleaning-rule-order-makes-idempotence-provable)):

| Rule | Effect |
| --- | --- |
| Unicode normalization | consistent code points |
| Control & zero-width removal | strips `\u200b`, control chars |
| Whitespace collapsing | predictable spacing |
| `(cid:NNN)` & glyph artifacts | removes PDF extraction garbage |
| De-hyphenation | `dis-\ncounts` → `discounts` |
| Furniture removal | drops items *the parser typed* as page header/footer/number |

Two guarantees, enforced by tests:

- **Idempotence** — cleaning cleaned text is a no-op (property-tested with
  Hypothesis over arbitrary input).
- **Body text is sacred** — the default cleaner never removes an item the parser typed
  as body text.

## Opt-in profiles

Rules that *infer* removals without parser types are off by default, because a cleaning
rule that drops real content is invisible downstream:

```python
from supachunk import CleaningProfile

profile = CleaningProfile(
    detect_repeated_headers_footers=True,  # frequency-based furniture detection
    detect_toc=True,  # table-of-contents detection
    detect_boilerplate=True,  # boilerplate patterns
)
doc = build_canonical(items, profile=profile)
```

Turn these on when your parser can't type furniture and your corpus needs it — and
check the cleaning report when you do. The triggers are deliberately narrow:
repeated header/footer detection needs identical normalized text on **three or
more distinct pages** (≤ 80 chars), ToC detection needs **three or more
dot-leader lines** in one item, boilerplate matches copyright patterns in short
items (≤ 200 chars) — and none of them ever fire on parser-typed headings.

## Custom cleaners

Any callable with the `Cleaner` signature plugs in, **replacing the built-in
entirely** (the `profile` argument is then ignored) — this is the integration
point for tools like TextPraline:

```python
def my_cleaner(item: ParserItem, report: CleaningReport) -> str | None:
    text = external_tool.clean(item.text)
    if not text:
        report.record("my_cleaner.dropped_empty")
        return None  # drop the item
    return text


doc = build_canonical(items, cleaner=my_cleaner)
```

Return the cleaned text, or `None` to drop the item. Record what you remove.

## The cleaning report

Every build counts removals per rule:

```python
doc.cleaning_report.removals_by_rule
# {"furniture.page_header": 24, "dehyphenation": 310, ...}
```

Monitor this across your corpus: a rule whose counts jump after a parser upgrade is how
you catch over-deletion *before* it degrades answers.
