"""LangChain text splitter adapter round-trip tests."""

from __future__ import annotations

import pytest

langchain_text_splitters = pytest.importorskip(
    "langchain_text_splitters", reason="requires supachunk[langchain]"
)

pytestmark = pytest.mark.skip(reason="M3 scaffold: LangChain adapter not implemented yet")


def test_round_trip_langchain(parser_items) -> None:
    raise NotImplementedError


def test_whitespace_altering_splitter_uses_fuzzy_alignment(parser_items) -> None:
    raise NotImplementedError
