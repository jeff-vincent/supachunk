"""Per-splitter round-trip tests (spec section 10), including splitters that
alter whitespace. Each module skips when its splitter extra is not installed.
"""

from __future__ import annotations

import pytest

semchunk = pytest.importorskip("semchunk", reason="requires supachunk[semchunk]")

pytestmark = pytest.mark.skip(reason="M3 scaffold: semchunk adapter not implemented yet")


def test_round_trip_semchunk(parser_items) -> None:
    raise NotImplementedError
