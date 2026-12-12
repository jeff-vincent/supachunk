"""T1 acceptance: CachedEmbedder hit/miss, role keys, persistence (offline)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from h2h.embed import CachedEmbedder, EncodeFn


class FakeModel:
    """Deterministic fake: vector encodes (text length, role); counts calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple[str, ...], str]] = []

    def encode(self, texts: Sequence[str], role: str) -> list[list[float]]:
        self.calls.append((tuple(texts), role))
        return [[float(len(t)), 1.0 if role == "query" else 0.0] for t in texts]


@pytest.fixture
def fake() -> FakeModel:
    return FakeModel()


def encoder(fake: FakeModel, path: Path | None = None) -> CachedEmbedder:
    encode: EncodeFn = fake.encode
    return CachedEmbedder("fake-model", encode, cache_path=path)


def test_cache_miss_then_hit_makes_no_second_model_call(fake: FakeModel) -> None:
    emb = encoder(fake)
    first = emb.encode_passages(["alpha", "beta"])
    assert emb.misses == 2 and emb.hits == 0
    second = emb.encode_passages(["alpha", "beta"])
    assert second == first
    assert emb.hits == 2 and emb.misses == 2
    assert len(fake.calls) == 1  # zero new model calls on the repeat


def test_partial_miss_encodes_only_missing_texts_in_order(fake: FakeModel) -> None:
    emb = encoder(fake)
    emb.encode_passages(["alpha"])
    out = emb.encode_passages(["beta", "alpha", "gamma"])
    assert fake.calls[-1] == (("beta", "gamma"), "passage")
    assert out == [[4.0, 0.0], [5.0, 0.0], [5.0, 0.0]]  # original order preserved


def test_role_is_part_of_the_key(fake: FakeModel) -> None:
    emb = encoder(fake)
    passage = emb.encode_passages(["alpha"])[0]
    query = emb.encode_query("alpha")
    assert passage != query  # prompt-aware models differ per role
    assert emb.misses == 2
    emb.encode_query("alpha")
    assert emb.hits == 1


def test_identical_text_gets_identical_vectors(fake: FakeModel) -> None:
    # Parity contract item 1: same text, same vectors, across any arm's calls.
    emb = encoder(fake)
    a = emb.encode_passages(["shared chunk text"])[0]
    b = emb.encode_passages(["shared chunk text", "other"])[0]
    assert a == b


def test_cache_persists_across_instances(fake: FakeModel, tmp_path: Path) -> None:
    db = tmp_path / "cache.sqlite"
    emb1 = encoder(fake, db)
    vec = emb1.encode_passages(["alpha"])[0]
    emb1.close()
    emb2 = encoder(fake, db)
    assert emb2.encode_passages(["alpha"])[0] == pytest.approx(vec)
    assert emb2.hits == 1 and emb2.misses == 0
    assert len(fake.calls) == 1


def test_different_model_id_does_not_share_cache(fake: FakeModel, tmp_path: Path) -> None:
    db = tmp_path / "cache.sqlite"
    encode: EncodeFn = fake.encode
    CachedEmbedder("model-a", encode, cache_path=db).encode_passages(["alpha"])
    emb_b = CachedEmbedder("model-b", encode, cache_path=db)
    emb_b.encode_passages(["alpha"])
    assert emb_b.misses == 1 and emb_b.hits == 0
