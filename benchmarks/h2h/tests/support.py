"""Shared offline test helpers."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence


def fake_encode(texts: Sequence[str], role: str) -> list[list[float]]:
    """Deterministic unit vectors from text hashes (bag-of-words geometry:
    texts sharing words land closer)."""
    out = []
    for text in texts:
        dims = [0.0] * 32
        for word in text.lower().split():
            digest = int(hashlib.sha256(word.encode()).hexdigest(), 16)
            dims[digest % 32] += 1.0
        norm = math.sqrt(sum(d * d for d in dims)) or 1.0
        out.append([d / norm for d in dims])
    return out
