"""Download the pinned PDF corpus (M6.2 PDF gate).

Documents chosen so the naive baseline *should* struggle (per the M6.2
protocol): two-column ACL papers with running footers/page numbers and
hyphenated line breaks (ACL Anthology, CC-BY 4.0) and a long single-column
US government report with running headers/footers and sentences crossing
page breaks (NIST, public domain). Files land in benchmarks/data/pdf/
(gitignored); gold evidence lives in pdf_gold.jsonl (committed).
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

FILES = {
    # Two-column, running footers, hyphenated line breaks (CC-BY 4.0):
    "bert": "https://aclanthology.org/N19-1423.pdf",
    "bart": "https://aclanthology.org/2020.acl-main.703.pdf",
    "sbert": "https://aclanthology.org/D19-1410.pdf",
    # Single-column government report, running headers/footers, long
    # cross-page sentences (NIST, public domain):
    "nist-800-63-3": "https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-63-3.pdf",
}

DATA_DIR = Path(__file__).parent / "data" / "pdf"


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        target = DATA_DIR / f"{name}.pdf"
        if target.exists():
            print(f"exists {name}.pdf ({target.stat().st_size} bytes)")
            continue
        request = urllib.request.Request(url, headers={"User-Agent": "supachunk-bench/0.1"})
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            target.write_bytes(response.read())
        print(f"downloaded {name}.pdf ({target.stat().st_size} bytes)")
    print(f"PDF corpus ready in {DATA_DIR}")


if __name__ == "__main__":
    main()
