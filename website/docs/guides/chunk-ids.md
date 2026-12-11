---
id: chunk-ids
title: Chunk IDs
sidebar_position: 4
---

# Chunk IDs

supachunk chunk IDs are **deterministic, content-derived and versioned**. The
schema-v2 recipe:

```text
chunk_id = sha256("supachunk-id" \0 "2" \0 canonical_hash \0 occurrence \0 normalize(chunk_text))
```

where `normalize` collapses whitespace runs to single spaces and strips the
ends, and `occurrence` is the 0-based ordinal of this chunk among chunks with
*identical normalized text* in the same document. The ordinal keeps repeated
boilerplate (legal disclaimers, safety warnings) from colliding — without it,
ID-keyed payload upserts silently collapse duplicates and `stitch()` loses
locations. Because it counts only identical chunks, it is stable under edits
anywhere else in the document; the one caveat is that adding or removing an
*earlier duplicate of the same text* shifts the ordinals of later duplicates
in that group. The full hex digest is used — no truncation.
Unknown schema versions raise `ValueError` instead of guessing; schema v1
(no ordinal) remains available via `schema_version=1`.

## Why content-derived?

Teams with living corpora re-ingest constantly. Positional or random IDs force a full
re-embed on every re-ingest, even when most text didn't change. With content-derived
IDs:

- **Unchanged document → identical IDs.** Re-ingest is a no-op upsert.
- **One edited paragraph → a few changed IDs.** Diff old and new ID sets to find
  exactly which chunks need re-embedding; everything else keeps its vector.
- **Same text in two documents → different IDs**, because `canonical_hash` is part of
  the hash. Identity is scoped to the document version.

## Normalization

Chunk text is normalized before hashing so IDs survive *cosmetic* whitespace
differences but nothing else. For schema v1 that means whitespace collapsing
and stripping only — case, punctuation and Unicode form all change the ID.

## Schema versioning and golden vectors

The ID recipe is governed by `ID_SCHEMA_VERSION`. The rules:

1. Any change to the recipe (hash function, normalization, field order) **must** bump
   the version.
2. Each version's behaviour is pinned by **golden-vector tests** — fixed inputs with
   known expected IDs, committed to the repo
   ([`tests/golden/chunk_ids_v1.json`](https://github.com/jeff-vincent/supachunk/blob/main/tests/golden/chunk_ids_v1.json)).
3. Golden vectors for a released version are **never edited**. A failing golden test
   means you broke determinism, not that the test needs updating.

This makes ID stability an enforced contract rather than a hope: if your vector store
has millions of chunks keyed by v1 IDs, no library upgrade may silently change what
those IDs would be.

```python
from supachunk.ids import ID_SCHEMA_VERSION, chunk_id

cid = chunk_id(text, doc.canonical_hash)  # current schema
cid = chunk_id(text, doc.canonical_hash, schema_version=1)  # pinned
```
