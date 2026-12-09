---
id: installation
title: Installation
sidebar_position: 2
---

# Installation

supachunk requires **Python 3.10 or newer** and is tested on Linux, macOS and Windows.

```bash
pip install supachunk
```

The core has **zero required dependencies** — it runs in memory on `str` and uses only
the standard library (including `sqlite3` for the standalone fallback store).

## Splitter extras

Splitter adapters import their splitter lazily. Install the extra for the splitter you
use:

```bash
pip install "supachunk[semchunk]"     # semchunk
pip install "supachunk[chonkie]"      # Chonkie
pip install "supachunk[langchain]"    # langchain-text-splitters
```

## Database clients

Document stores **wrap the database client you already have** — supachunk never opens
connections itself, so no database driver is ever a supachunk dependency. Install
whichever client your stack uses, as you normally would:

```bash
pip install pymongo          # MongoDB Atlas Vector Search
pip install psycopg          # Postgres + pgvector
pip install qdrant-client    # Qdrant
pip install chromadb         # Chroma
```

See [Document stores](./guides/document-stores.md) for how each backend colocates
canonical documents with your vectors.

## Development install

```bash
git clone https://github.com/jeff-vincent/span-aware-chunk-enhancer
cd span-aware-chunk-enhancer
pip install -e . --group dev
pytest
```
