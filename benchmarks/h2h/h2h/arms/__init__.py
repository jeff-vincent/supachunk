"""Arm registry. Competitor arms (T6) register here as they land."""

from __future__ import annotations

from collections.abc import Callable

from h2h.arms.naive import NaiveArm
from h2h.arms.neighbor import NeighborArm
from h2h.arms.supachunk_arm import SupachunkArm, SupachunkExpandArm, SupachunkSentenceArm
from h2h.types import Arm

ARMS: dict[str, Callable[[], Arm]] = {
    "naive": NaiveArm,
    "neighbor": NeighborArm,
    "sc": SupachunkArm,
    "sc+expand": SupachunkExpandArm,
    "sc-sent": SupachunkSentenceArm,
}


def make_arm(arm_id: str) -> Arm:
    return ARMS[arm_id]()
