---
id: canonical
title: supachunk.canonical
sidebar_position: 1
---

# `supachunk.canonical`

Canonical text builder and segment table.

## `build_canonical`

```python
def build_canonical(
    items: Iterable[ParserItem],
    *,
    cleaner: Cleaner | None = None,
    profile: CleaningProfile | None = None,
    separator: str = "\n\n",
) -> CanonicalDocument
```

Cleans each item, concatenates with `separator`, records the segment table, and
computes `canonical_hash` and the boundary index. `cleaner` replaces the built-in
cleaner entirely; `profile` configures the built-in one. Cleaning runs before
concatenation, so spans never need remapping.

## `ParserItem`

```python
@dataclass(frozen=True)
class ParserItem:
    text: str
    item_type: ItemType = ItemType.PARAGRAPH
    page_index: int | None = None  # zero-based PDF page index
    page_label: str | None = None  # printed label, when known
    section_path: tuple[str, ...] = ()  # heading breadcrumb, outermost first
```

## `ItemType`

```python
class ItemType(str, Enum):
    PARAGRAPH = "paragraph"
    HEADING = "heading"
    TABLE = "table"
    FOOTNOTE = "footnote"
    CAPTION = "caption"
    PAGE_HEADER = "page_header"  # furniture: removed by default cleaner
    PAGE_FOOTER = "page_footer"
    PAGE_NUMBER = "page_number"
```

## `Segment`

```python
@dataclass(frozen=True)
class Segment:
    span: Span
    item_type: ItemType
    page_index: int | None
    page_label: str | None
    section_path: tuple[str, ...]
```

## `SegmentTable`

```python
@dataclass(frozen=True)
class SegmentTable:
    segments: tuple[Segment, ...]   # ordered, non-overlapping

    def segment_at(self, offset: int) -> Segment
    def segments_in(self, span: Span) -> Sequence[Segment]
    def pages_in(self, span: Span) -> Sequence[int]
    def section_path_at(self, offset: int) -> tuple[str, ...]
```

All lookups are bisect-based.

## `CanonicalDocument`

```python
@dataclass(frozen=True)
class CanonicalDocument:
    text: str
    canonical_hash: str
    segments: SegmentTable
    cleaning_report: CleaningReport
    boundary_index: BoundaryIndex | None
```

Immutable. Keys the [document store](./store.md).
