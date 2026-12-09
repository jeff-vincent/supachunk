"""End-to-end pipeline test mirroring the spec section 8 API sketch:

build_canonical -> store.put -> align -> to_payload -> (fake vector search)
-> from_payload -> stitch -> render.

Also covers page attribution across page breaks and printed labels that differ
from PDF indexes (spec section 10).
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="scaffold: pipeline pending M1-M4 implementations")


def test_ingest_to_context_round_trip(parser_items) -> None:
    raise NotImplementedError


def test_chunk_inside_page_across_page_break_and_across_sections(parser_items) -> None:
    raise NotImplementedError


def test_printed_page_labels_differ_from_pdf_indexes(parser_items) -> None:
    raise NotImplementedError


def test_llm_never_sees_text_that_cleaning_removed(parser_items) -> None:
    raise NotImplementedError
