"""Exact cosine kNN (parity contract item 2).

The supachunk arm searches through this index; competitor arms use their
framework's in-memory store, and a unit test asserts every path matches
brute-force numpy on a fixed set, up to ties. No ANN anywhere.

Deterministic: scores sort descending with insertion order breaking ties.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import numpy.typing as npt


def _normalize(matrix: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0.0] = 1.0
    return (matrix / norms).astype(np.float32)


class ExactIndex:
    """In-memory exact cosine similarity search."""

    def __init__(self) -> None:
        self._ids: list[str] = []
        self._vectors: npt.NDArray[np.float32] | None = None

    def add(self, ids: Sequence[str], vectors: Sequence[Sequence[float]]) -> None:
        if len(ids) != len(vectors):
            raise ValueError(f"{len(ids)} ids for {len(vectors)} vectors")
        if not ids:
            return
        block = _normalize(np.asarray(vectors, dtype=np.float32))
        if self._vectors is None:
            self._vectors = block
        else:
            if block.shape[1] != self._vectors.shape[1]:
                raise ValueError(f"dimension {block.shape[1]} != {self._vectors.shape[1]}")
            self._vectors = np.vstack([self._vectors, block])
        self._ids.extend(ids)

    def __len__(self) -> int:
        return len(self._ids)

    def search(self, vector: Sequence[float], k: int) -> list[tuple[str, float]]:
        """Top-``k`` (id, cosine score), descending; insertion order breaks ties."""
        if self._vectors is None or k <= 0:
            return []
        query = _normalize(np.asarray([vector], dtype=np.float32))[0]
        scores = self._vectors @ query
        k = min(k, len(self._ids))
        # argsort of -scores is stable, so equal scores keep insertion order.
        order = np.argsort(-scores, kind="stable")[:k]
        return [(self._ids[i], float(scores[i])) for i in order]
