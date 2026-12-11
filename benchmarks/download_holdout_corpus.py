"""Download the pinned holdout corpus (Starlette docs, BSD-3-Clause).

A *different* documentation project from the dev corpus (FastAPI), pinned to
tag 0.38.0 so the committed gold evidence in holdout_gold.jsonl cannot
drift. Holdout discipline: this set is for final numbers only — nothing is
tuned against it. Files land in benchmarks/data/holdout/ (gitignored).
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

REF = "0.38.0"
BASE = f"https://raw.githubusercontent.com/encode/starlette/{REF}/docs"
FILES = {
    "applications": f"{BASE}/applications.md",
    "requests": f"{BASE}/requests.md",
    "responses": f"{BASE}/responses.md",
    "routing": f"{BASE}/routing.md",
    "middleware": f"{BASE}/middleware.md",
    "background": f"{BASE}/background.md",
    "staticfiles": f"{BASE}/staticfiles.md",
    "websockets": f"{BASE}/websockets.md",
    "testclient": f"{BASE}/testclient.md",
}

DATA_DIR = Path(__file__).parent / "data" / "holdout"


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        target = DATA_DIR / f"{name}.md"
        with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310
            target.write_bytes(response.read())
        print(f"downloaded {name}.md ({target.stat().st_size} bytes)")
    print(f"holdout corpus ready in {DATA_DIR} (Starlette {REF}, BSD-3-Clause)")


if __name__ == "__main__":
    main()
