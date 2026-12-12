"""Cached, capped LLM calls (SPEC section 9 caching/limits; used by T3
drafting and later by the T10 generate/judge pipeline).

Every call is cached in SQLite keyed by ``(role, model_id, sha256(prompt))``,
so a repeat run makes zero new calls. ``H2H_MAX_LLM_CALLS`` aborts the run
when exceeded (``H2H_MAX_LLM_USD`` arrives with the T10 pricing table).

Provider: Anthropic (user decision 2026-12-11, lightweight models). Model ids
come from the environment so they can be re-pinned without code changes:
``H2H_DRAFT_MODEL`` (default ``claude-haiku-5-5``, the current lightweight
tier per the pinned SDK's model literals).

Note: anthropic 2.x removed the ``temperature`` parameter from
``messages.create``. Reproducibility here comes from the exact-prompt cache;
the T10 generate/judge pipeline must revisit determinism controls when it
pins its models.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import anthropic

DEFAULT_DRAFT_MODEL = os.environ.get("H2H_DRAFT_MODEL", "claude-haiku-5-5")

CallFn = Callable[[str, str], str]
"""(model_id, prompt) -> completion text."""


class LLMCallCapExceeded(RuntimeError):
    pass


@dataclass
class SpendMeter:
    """Token/price accounting shared by every call; ``H2H_MAX_LLM_USD``
    aborts a run that would exceed the budget. Prices come from the
    environment (``H2H_USD_PER_MTOK_IN``/``_OUT``) so the cap is meaningful
    only when they are set — ``plan`` plus the call cap guard the rest."""

    usd_per_mtok_in: float = float(os.environ.get("H2H_USD_PER_MTOK_IN", "0"))
    usd_per_mtok_out: float = float(os.environ.get("H2H_USD_PER_MTOK_OUT", "0"))
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens

    @property
    def usd(self) -> float:
        return (
            self.input_tokens * self.usd_per_mtok_in + self.output_tokens * self.usd_per_mtok_out
        ) / 1_000_000


class CachedLLM:
    """Exact-prompt cache with hard call and spend caps."""

    def __init__(
        self,
        call: CallFn,
        cache_path: Path | None = None,
        meter: SpendMeter | None = None,
    ) -> None:
        self._call = call
        self.meter = meter
        self.calls_made = 0
        self.cache_hits = 0
        self.max_calls = int(os.environ.get("H2H_MAX_LLM_CALLS", "0")) or None
        self.max_usd = float(os.environ.get("H2H_MAX_LLM_USD", "0")) or None
        self._db = sqlite3.connect(str(cache_path) if cache_path is not None else ":memory:")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS llm_cache ("
            " role TEXT NOT NULL, model_id TEXT NOT NULL, prompt_sha TEXT NOT NULL,"
            " completion TEXT NOT NULL,"
            " PRIMARY KEY (role, model_id, prompt_sha))"
        )
        self._db.commit()

    def complete(self, role: str, model_id: str, prompt: str) -> str:
        sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        row = self._db.execute(
            "SELECT completion FROM llm_cache WHERE role = ? AND model_id = ? AND prompt_sha = ?",
            (role, model_id, sha),
        ).fetchone()
        if row is not None:
            self.cache_hits += 1
            return str(row[0])
        if self.max_calls is not None and self.calls_made >= self.max_calls:
            raise LLMCallCapExceeded(
                f"H2H_MAX_LLM_CALLS={self.max_calls} reached; raise the cap to continue"
            )
        if self.max_usd is not None and self.meter is not None and self.meter.usd >= self.max_usd:
            raise LLMCallCapExceeded(
                f"H2H_MAX_LLM_USD={self.max_usd} reached (${self.meter.usd:.2f} spent)"
            )
        completion = self._call(model_id, prompt)
        self.calls_made += 1
        self._db.execute(
            "INSERT OR REPLACE INTO llm_cache (role, model_id, prompt_sha, completion)"
            " VALUES (?, ?, ?, ?)",
            (role, model_id, sha, completion),
        )
        self._db.commit()
        return completion

    def close(self) -> None:
        self._db.close()


def anthropic_call(*, max_tokens: int = 1024, meter: SpendMeter | None = None) -> CallFn:
    """CallFn over the Anthropic Messages API (needs ``ANTHROPIC_API_KEY``).

    Records token usage into ``meter`` when given, feeding the USD cap.
    """
    client: anthropic.Anthropic | None = None

    def call(model_id: str, prompt: str) -> str:
        nonlocal client
        if client is None:
            import anthropic as anthropic_sdk

            client = anthropic_sdk.Anthropic()
        response = client.messages.create(
            model=model_id,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        if meter is not None:
            meter.add(response.usage.input_tokens, response.usage.output_tokens)
        return "".join(block.text for block in response.content if block.type == "text")

    return call


def openai_call(*, max_tokens: int = 1024, meter: SpendMeter | None = None) -> CallFn:
    """CallFn over the OpenAI Responses API (needs ``OPENAI_API_KEY``).

    The cross-vendor audit judge runs through this (SPEC amendment 5: the
    primary roles are all Anthropic by owner decision, so a second vendor
    re-judges the 100-pair audit sample to bound same-family bias).
    """
    client: Any = None

    def call(model_id: str, prompt: str) -> str:
        nonlocal client
        if client is None:
            import openai as openai_sdk

            client = openai_sdk.OpenAI()
        response = client.responses.create(
            model=model_id, input=prompt, max_output_tokens=max_tokens
        )
        if meter is not None and response.usage is not None:
            meter.add(response.usage.input_tokens, response.usage.output_tokens)
        return str(response.output_text)

    return call
