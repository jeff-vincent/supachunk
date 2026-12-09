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
def default_cleaner(profile: CleaningProfile | None = None) -> Cleaner
```

Builds the built-in cleaner. Guarantees: idempotent; never removes items the parser
typed as body text.

## `CleaningProfile`

```python
@dataclass(frozen=True)
class CleaningProfile:
    # conservative defaults, always safe:
    unicode_normalize: bool = True
    strip_control_and_zero_width: bool = True
    collapse_whitespace: bool = True
    remove_cid_artifacts: bool = True
    dehyphenate_line_breaks: bool = True
    drop_parser_typed_furniture: bool = True

    # opt-in inference rules, off by default:
    detect_repeated_headers_footers: bool = False
    detect_toc: bool = False
    detect_boilerplate: bool = False
```

## `CleaningReport`

```python
@dataclass
class CleaningReport:
    removals_by_rule: dict[str, int]

    def record(self, rule: str, count: int = 1) -> None
```

One report accumulates across a whole `build_canonical` call and is attached to the
resulting `CanonicalDocument`.
