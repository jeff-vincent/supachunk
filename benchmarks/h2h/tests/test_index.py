"""T1 acceptance: ExactIndex equals numpy brute force, deterministic ties."""

from __future__ import annotations

import numpy as np
import pytest

from h2h.index import ExactIndex


def brute_force(
    vectors: np.ndarray, ids: list[str], query: np.ndarray, k: int
) -> list[tuple[str, float]]:
    normed = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    q = query / np.linalg.norm(query)
    scores = normed @ q
    order = np.argsort(-scores, kind="stable")[:k]
    return [(ids[i], float(scores[i])) for i in order]


def test_matches_numpy_brute_force_on_random_data() -> None:
    rng = np.random.default_rng(7)
    vectors = rng.normal(size=(200, 32)).astype(np.float32)
    ids = [f"chunk-{i}" for i in range(len(vectors))]
    index = ExactIndex()
    index.add(ids[:120], vectors[:120].tolist())  # two add batches
    index.add(ids[120:], vectors[120:].tolist())
    for qi in range(10):
        query = rng.normal(size=32).astype(np.float32)
        got = index.search(query.tolist(), k=10)
        want = brute_force(vectors, ids, query, k=10)
        assert [g[0] for g in got] == [w[0] for w in want]
        assert [g[1] for g in got] == pytest.approx([w[1] for w in want], abs=1e-5), qi


def test_ties_break_by_insertion_order() -> None:
    index = ExactIndex()
    index.add(["b", "a", "c"], [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    got = index.search([1.0, 0.0], k=3)
    assert [g[0] for g in got] == ["b", "a", "c"]


def test_scores_are_cosine() -> None:
    index = ExactIndex()
    index.add(["x", "y"], [[2.0, 0.0], [0.0, 3.0]])  # magnitudes must not matter
    got = dict(index.search([1.0, 0.0], k=2))
    assert got["x"] == pytest.approx(1.0)
    assert got["y"] == pytest.approx(0.0)


def test_k_larger_than_index_and_empty_index() -> None:
    index = ExactIndex()
    assert index.search([1.0, 0.0], k=5) == []
    index.add(["only"], [[1.0, 1.0]])
    assert len(index.search([1.0, 0.0], k=5)) == 1
    assert len(index) == 1


def test_dimension_mismatch_rejected() -> None:
    index = ExactIndex()
    index.add(["a"], [[1.0, 0.0]])
    with pytest.raises(ValueError, match="dimension"):
        index.add(["b"], [[1.0, 0.0, 0.0]])
