"""Download the pinned real corpus (FastAPI docs, MIT license).

Pinned to tag 0.115.0 so the committed gold evidence in real_gold.jsonl can
never drift. Files land in benchmarks/data/real/ (gitignored).
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

REF = "0.115.0"
BASE = f"https://raw.githubusercontent.com/fastapi/fastapi/{REF}/docs/en/docs"
FILES = {
    "async": f"{BASE}/async.md",
    "query-params": f"{BASE}/tutorial/query-params.md",
    "path-params": f"{BASE}/tutorial/path-params.md",
    "body": f"{BASE}/tutorial/body.md",
    "handling-errors": f"{BASE}/tutorial/handling-errors.md",
    "middleware": f"{BASE}/tutorial/middleware.md",
    "first-steps": f"{BASE}/tutorial/first-steps.md",
    "response-status-code": f"{BASE}/tutorial/response-status-code.md",
    "cookie-params": f"{BASE}/tutorial/cookie-params.md",
    "header-params": f"{BASE}/tutorial/header-params.md",
    "static-files": f"{BASE}/tutorial/static-files.md",
    "background-tasks": f"{BASE}/tutorial/background-tasks.md",
}

DATA_DIR = Path(__file__).parent / "data" / "real"


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        target = DATA_DIR / f"{name}.md"
        with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310
            target.write_bytes(response.read())
        print(f"downloaded {name}.md ({target.stat().st_size} bytes)")
    print(f"corpus ready in {DATA_DIR} (FastAPI {REF}, MIT license)")


if __name__ == "__main__":
    main()
