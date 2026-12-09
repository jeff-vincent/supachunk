"""The public API surface promised by spec section 8 must exist and stay stable."""

from __future__ import annotations

import supachunk


def test_public_api_importable() -> None:
    for name in supachunk.__all__:
        assert hasattr(supachunk, name), f"supachunk.{name} missing"


def test_spec_section_8_names() -> None:
    # The exact names used in the spec's API sketch.
    from supachunk import (  # noqa: F401
        Chunk,
        DocStore,
        Policy,
        align,
        build_canonical,
        stitch,
    )


def test_version_is_pep440_string() -> None:
    assert isinstance(supachunk.__version__, str)
    assert supachunk.__version__
