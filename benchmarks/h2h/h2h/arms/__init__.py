"""Arm registry."""

from __future__ import annotations

from collections.abc import Callable

from h2h.arms.docling_hybrid import DoclingHybridArm
from h2h.arms.lc_parent import LangChainParentArm
from h2h.arms.li_automerge import LlamaIndexAutoMergeArm
from h2h.arms.li_window import LlamaIndexWindowArm
from h2h.arms.naive import NaiveArm
from h2h.arms.neighbor import NeighborArm
from h2h.arms.supachunk_arm import SupachunkArm, SupachunkExpandArm, SupachunkSentenceArm
from h2h.types import Arm

ARMS: dict[str, Callable[[], Arm]] = {
    "naive": NaiveArm,
    "li-window": LlamaIndexWindowArm,
    "li-automerge": LlamaIndexAutoMergeArm,
    "lc-parent": LangChainParentArm,
    "docling-hybrid": DoclingHybridArm,
    "neighbor": NeighborArm,
    "sc": SupachunkArm,
    "sc+expand": SupachunkExpandArm,
    "sc-sent": SupachunkSentenceArm,
}

#: Arms that run on any text corpus (docling-hybrid needs parseable sources).
TEXT_ARMS = [a for a in ARMS if a != "docling-hybrid"]


def make_arm(arm_id: str) -> Arm:
    return ARMS[arm_id]()
