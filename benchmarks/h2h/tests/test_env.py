"""T0 acceptance: env reporting and pin verification (offline, no models)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

H2H_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(H2H_ROOT))

from h2h.run import TIKTOKEN_CACHE, collect_env, main, pinned_packages  # noqa: E402


def test_h2h_group_pins_are_exact_and_installed() -> None:
    pins = pinned_packages()
    assert len(pins) >= 10  # every vendor arm's packages are pinned
    env = collect_env()
    installed = env["installed"]
    assert isinstance(installed, dict)
    mismatched = {n: (p, installed[n]) for n, p in pins.items() if installed[n] != p}
    assert not mismatched, f"installed versions differ from pins: {mismatched}"


def test_env_command_writes_env_json() -> None:
    assert main(["env"]) == 0
    env = json.loads((H2H_ROOT / "results" / "env.json").read_text())
    assert env["git_commit"]
    assert env["pinned"] == pinned_packages()
    for name, pin in env["pinned"].items():
        assert env["installed"][name] == pin, name


def test_tiktoken_cache_is_prefetched_and_offline() -> None:
    """A3: cl100k_base must load from the local cache without the network."""
    import os

    assert TIKTOKEN_CACHE.is_dir() and any(TIKTOKEN_CACHE.iterdir()), (
        "run `python -m h2h.run prefetch-tiktoken` once (needs network)"
    )
    os.environ["TIKTOKEN_CACHE_DIR"] = str(TIKTOKEN_CACHE)
    import tiktoken

    enc = tiktoken.get_encoding("cl100k_base")
    assert enc.encode("supachunk") != []
