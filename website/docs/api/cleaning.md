---
id: cleaning
title: supachunk.cleaning
sidebar_position: 2
---

# `supachunk.cleaning`

Per-item cleaning: conservative default, opt-in profiles, cleaning report.

## `Cleaner` (protocol)

```python
class Cleaner(Protocol):
    def __call__(self, item: ParserItem, report: CleaningReport) -> str | None: ...
```

Returns cleaned text, or `None` to drop the item. Implementations record removals in
`report`. Any conforming callable plugs into `build_canonical(cleaner=...)`.

## `default_cleaner`

```python
def default_cleaner(
    profile: CleaningProfile | None = None,
    *,
    vocabulary: HyphenationVocabulary | None = None,
) -> Cleaner
```

Builds the built-in cleaner. Guarantees: idempotent; never removes items the parser
typed as body text. `vocabulary` feeds conservative dehyphenation; `build_canonical`
supplies the document's own vocabulary automatically. Without one, conservative mode
never joins — it only removes the line break and keeps the hyphen.

## `CleaningProfile`

```python
@dataclass(frozen=True)
class CleaningProfile:
    # conservative defaults:
    unicode_normalize: bool = True
    strip_control_and_zero_width: bool = True
    collapse_whitespace: bool = True
    remove_cid_artifacts: bool = True
    dehyphenate: Literal["off", "conservative", "aggressive"] = "conservative"
    dehyphenation_wordlist: frozenset[str] = frozenset()
    drop_parser_typed_furniture: bool = True

    # opt-in inference rules, off by default:
    detect_repeated_headers_footers: bool = False
    detect_toc: bool = False
    detect_boilerplate: bool = False

    # deprecated: use dehyphenate ("aggressive"/"off")
    dehyphenate_line_breaks: bool | None = None
```

`dehyphenate` modes:

- `"conservative"` (default): at a line-break hyphen between alphabetic fragments, join
  only when the joined word is attested in the document vocabulary (or
  `dehyphenation_wordlist`) **and** the hyphenated form is not attested inside a line
  elsewhere. Every other case — ambiguous, unknown, numeric like `2021-\n2022` — keeps
  the hyphen and removes only the line break.
- `"aggressive"`: every line-break hyphen joins (the pre-0.2 behavior).
- `"off"`: line-break hyphens are left for whitespace collapsing.

## `HyphenationVocabulary` / `build_hyphenation_vocabulary`

```python
@dataclass(frozen=True)
class HyphenationVocabulary:
    joined_words: frozenset[str]        # words attested within a single line
    inline_hyphenated: frozenset[str]   # "x-y" pairs attested inside a line


def build_hyphenation_vocabulary(texts: Iterable[str]) -> HyphenationVocabulary
```

Attestation sets (lowercase keys) scanned from raw, pre-cleaning text.
`build_canonical` builds one per document; build your own across a corpus and pass it
to `default_cleaner(vocabulary=...)` to share attestations between documents.

## `CleaningReport`

```python
@dataclass
class CleaningReport:
    removals_by_rule: dict[str, int]

    def record(self, rule: str, count: int = 1) -> None
```

One report accumulates across a whole `build_canonical` call and is attached to the
resulting `CanonicalDocument`.
