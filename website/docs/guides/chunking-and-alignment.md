---
id: chunking-and-alignment
title: Chunking & alignment
sidebar_position: 3
---

# Chunking & alignment

supachunk is **not a chunker**. Chunk with whatever splitter you like — then `align`
maps each chunk string back to an exact span in canonical text.

## The core: `align`

```python
from supachunk import align

chunks = align(doc, splitter_output_strings, doc_id="doc-1")
```

For each chunk string, `align`:

1. finds its **span** in `doc.text`,
2. resolves **pages** and **section path** from the segment table by bisect,
3. computes the **deterministic chunk ID**,
4. returns a full [`Chunk`](../concepts/chunks.md).

Consecutive chunks align left-to-right, so repeated text resolves to the next
unconsumed occurrence. The cursor only requires each chunk to start *after the
previous chunk's start*, so overlap-based chunking strategies align correctly too.
After any alignment — exact or fuzzy — the chunk's `display_text` is the canonical
slice, not the splitter's string: canonical text stays the single text authority.

## Exact vs fuzzy alignment

- **Exact** — when the splitter returns verbatim slices of its input (semchunk, most
  Chonkie chunkers), alignment is a string search and `alignment_confidence == 1.0`.
  Splitters that only add leading/trailing whitespace also align exactly, via a
  stripped second pass.
- **Fuzzy fallback** — some splitters alter interior whitespace. A documented
  whitespace-tolerant fallback (the chunk's tokens matched with any whitespace
  between them) finds the span; confidence is the similarity ratio between the
  chunk text and the matched canonical slice, so `alignment_confidence < 1.0`.
- **Explicit failure** — below `min_confidence` (default 0.9), `align` raises
  `AlignmentError` rather than guessing. Silent misalignment would corrupt every
  downstream feature.

```python
from supachunk import AlignConfig

chunks = align(
    doc,
    splitter(doc.text),
    doc_id="doc-1",
    config=AlignConfig(allow_fuzzy=True, min_confidence=0.9),
)
```

:::tip Always chunk `doc.text`
Feed the splitter **canonical text**, not raw parser output. Chunking anything else
makes verbatim alignment impossible.
:::

## Splitter adapters

Convenience wrappers run the splitter and align in one call, normalizing per-splitter
output shapes. Each imports its splitter lazily — install the matching extra.

### semchunk

```python
import semchunk
from supachunk.adapters.semchunk import align_semchunk

chunker = semchunk.chunkerify("gpt-4", chunk_size=256)
chunks = align_semchunk(doc, chunker, doc_id="doc-1")
```

### Chonkie

```python
from chonkie import RecursiveChunker
from supachunk.adapters.chonkie import align_chonkie

chunks = align_chonkie(doc, RecursiveChunker(), doc_id="doc-1")
```

Chonkie chunk objects carry start/end indices natively; the adapter trusts and verifies
them against canonical text instead of re-searching.

### LangChain

```python
from langchain_text_splitters import RecursiveCharacterTextSplitter
from supachunk.adapters.langchain import align_langchain

splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
chunks = align_langchain(doc, splitter, doc_id="doc-1")
```

Several LangChain splitters strip whitespace — expect `alignment_confidence` slightly
below 1.0 for those.

## Overlapping chunks

Overlap-based chunking strategies work fine: each chunk gets its own span, and
overlapping spans are deduplicated *at stitch time*, so overlap never reaches the
prompt twice.
