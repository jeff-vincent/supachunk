"""Token counting (parity contract item 3).

One tokenizer for every arm: tiktoken ``cl100k_base`` counts the exact
rendered context string. The supachunk arm plugs :func:`count_tokens` into
``Policy(token_counter=...)`` so no arm uses a different count.

``cl100k_base`` loads from the prefetched cache (A3: first use otherwise
needs the network); ``python -m h2h.run prefetch-tiktoken`` populates it.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import tiktoken

ENCODING_NAME = "cl100k_base"
_CACHE_DIR = Path(__file__).resolve().parent.parent / ".tiktoken_cache"


@lru_cache(maxsize=1)
def get_encoding() -> tiktoken.Encoding:
    if _CACHE_DIR.is_dir():
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(_CACHE_DIR))
    import tiktoken

    return tiktoken.get_encoding(ENCODING_NAME)


def count_tokens(text: str) -> int:
    """Token count of ``text`` — the only budget/cost measure in the harness."""
    return len(get_encoding().encode(text, disallowed_special=()))
