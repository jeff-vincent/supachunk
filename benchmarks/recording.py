"""Shared benchmark constants, encoder factory and results recording (M6 suite).

Lives in a named module (not conftest) because ``conftest`` is not an
importable name once more than one conftest exists in the repo — the H2H
harness has its own under ``benchmarks/h2h/tests/``.
"""

from __future__ import annotations

import os
from typing import Any

MODEL_NAME = os.environ.get("SUPACHUNK_BENCH_MODEL", "MongoDB/voyage-4-nano")
NUM_DOCS = int(os.environ.get("SUPACHUNK_BENCH_DOCS", "10"))
TOP_K = int(os.environ.get("SUPACHUNK_BENCH_K", "5"))
BUDGET_TOKENS = int(os.environ.get("SUPACHUNK_BENCH_BUDGET", "800"))

RESULTS: dict[str, str] = {}


def record(metric: str, value: str) -> None:
    RESULTS[metric] = value


def _encoder(model: Any, kind: str) -> Any:
    prompts = getattr(model, "prompts", None) or {}
    prompt_name = kind if kind in prompts else None

    def encode(texts: Any) -> list[list[float]]:
        vectors = model.encode(
            list(texts),
            prompt_name=prompt_name,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vectors]

    return encode
