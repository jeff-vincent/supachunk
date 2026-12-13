"""Shared cached embedder (parity contract item 1).

Every arm embeds through one :class:`CachedEmbedder`, keyed by
``(model_id, role, sha256(text))``, so identical text gets identical vectors
in every arm and repeat runs make zero model calls. The cache is SQLite
(in-memory by default, on disk when given a path) and stores float32 vectors.

The ``role`` ("passage" or "query") is part of the key because prompt-aware
models (e.g. voyage profiles in sentence-transformers) embed the same text
differently per role; all arms embed corpus text under the passage role, which
is what the parity contract requires.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

EncodeFn = Callable[[Sequence[str], str], list[list[float]]]
"""(texts, role) -> vectors; role is "passage" or "query"."""


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CachedEmbedder:
    """Wraps a raw encode function with a persistent exact cache."""

    def __init__(self, model_id: str, encode: EncodeFn, cache_path: Path | None = None) -> None:
        self.model_id = model_id
        self._encode = encode
        self.hits = 0
        self.misses = 0
        self._db = sqlite3.connect(str(cache_path) if cache_path is not None else ":memory:")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS embeddings ("
            " model_id TEXT NOT NULL, role TEXT NOT NULL, text_sha TEXT NOT NULL,"
            " vector BLOB NOT NULL,"
            " PRIMARY KEY (model_id, role, text_sha))"
        )
        self._db.commit()

    def _lookup(self, role: str, sha: str) -> list[float] | None:
        row = self._db.execute(
            "SELECT vector FROM embeddings WHERE model_id = ? AND role = ? AND text_sha = ?",
            (self.model_id, role, sha),
        ).fetchone()
        if row is None:
            return None
        return np.frombuffer(row[0], dtype=np.float32).tolist()

    def _store(self, role: str, sha: str, vector: Sequence[float]) -> None:
        blob = np.asarray(vector, dtype=np.float32).tobytes()
        self._db.execute(
            "INSERT OR REPLACE INTO embeddings (model_id, role, text_sha, vector)"
            " VALUES (?, ?, ?, ?)",
            (self.model_id, role, sha, blob),
        )

    def _encode_role(self, texts: Sequence[str], role: str) -> list[list[float]]:
        shas = [_sha256(t) for t in texts]
        out: list[list[float] | None] = []
        missing: list[int] = []
        for i, sha in enumerate(shas):
            cached = self._lookup(role, sha)
            if cached is None:
                missing.append(i)
                out.append(None)
            else:
                self.hits += 1
                out.append(cached)
        if missing:
            self.misses += len(missing)
            fresh = self._encode([texts[i] for i in missing], role)
            if len(fresh) != len(missing):
                raise ValueError(f"encode returned {len(fresh)} vectors for {len(missing)} texts")
            for i, vector in zip(missing, fresh, strict=True):
                self._store(role, shas[i], vector)
                out[i] = list(vector)
            self._db.commit()
        return [v for v in out if v is not None]

    # Embedder protocol
    def encode_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return self._encode_role(texts, "passage")

    def encode_query(self, text: str) -> list[float]:
        return self._encode_role([text], "query")[0]

    def close(self) -> None:
        self._db.close()


def sentence_transformer_encode(model_id: str) -> EncodeFn:
    """Lazy-loading EncodeFn over sentence-transformers.

    Maps the harness roles onto the model's own prompt profile the same way
    the existing benchmarks do (``prompt_name`` "document"/"query" when the
    model defines them), so H2H vectors match the M6 runs.

    Out-of-memory robustness (amendment 20): long PDF passages at batch 16
    exhausted MPS GPU memory hours into the sealed run. On an OOM the batch
    size is halved (floor 1) and the MPS cache is cleared before retrying;
    the starting batch size is ``H2H_EMBED_BATCH`` (default 16).
    """
    import os

    model = None
    role_to_prompt = {"passage": "document", "query": "query"}
    batch_size = max(1, int(os.environ.get("H2H_EMBED_BATCH", "16")))

    def encode(texts: Sequence[str], role: str) -> list[list[float]]:
        nonlocal model, batch_size
        if model is None:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(model_id, trust_remote_code=True)
        prompts = getattr(model, "prompts", None) or {}
        prompt_name = role_to_prompt[role] if role_to_prompt[role] in prompts else None
        while True:
            try:
                vectors = model.encode(
                    list(texts),
                    prompt_name=prompt_name,
                    normalize_embeddings=True,
                    batch_size=batch_size,
                )
                break
            except RuntimeError as exc:  # torch.OutOfMemoryError subclasses RuntimeError
                if "memory" not in str(exc).lower() or batch_size <= 1:
                    raise
                batch_size = max(1, batch_size // 2)
                import torch

                if torch.backends.mps.is_available():
                    torch.mps.empty_cache()
        return [list(map(float, v)) for v in vectors]

    return encode
