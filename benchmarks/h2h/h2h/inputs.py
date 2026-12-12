"""TEST-input manifest (review r1.2 item 3): the guard pins the code via the
tag, but the corpora live gitignored on disk. ``freeze-inputs`` (P3) hashes
every TEST input into ``configs/inputs_manifest.json`` (committed), and the
P4 guard verifies the hashes, so the sealed run provably consumes the frozen
bytes. Docling caches are excluded as derived artifacts of pinned sources +
pinned parser versions.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

H2H_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = H2H_ROOT.parent.parent
MANIFEST_PATH = H2H_ROOT / "configs" / "inputs_manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def input_files() -> list[Path]:
    """Every gitignored file the TEST run reads, resolved to real files."""
    data = REPO_ROOT / "benchmarks" / "data"
    files = [
        data / "prose_prep" / "normalized_docs_test-prose-a.jsonl",
        data / "prose_prep" / "normalized_docs_test-prose-b.jsonl",
        data / "pdf_inhouse" / "out" / "page_texts.jsonl",
        data / "financebench" / "data" / "financebench_open_source.jsonl",
    ]
    files += sorted((data / "pdf_inhouse" / "selected").glob("*.pdf"))  # symlinks resolve below
    # Only the 84 referenced filings (the public index; review item 4).
    from h2h.corpora.financebench import load_questions, referenced_pdfs

    for name in referenced_pdfs(load_questions(data / "financebench")):
        files.append(data / "financebench" / "pdfs" / f"{name}.pdf")
    return files


def build_manifest() -> dict[str, str]:
    manifest = {}
    for path in input_files():
        if not path.exists():
            raise FileNotFoundError(f"TEST input missing: {path}")
        key = path.relative_to(REPO_ROOT).as_posix()
        manifest[key] = _sha256(path.resolve())
    return manifest


def freeze_inputs() -> Path:
    manifest = build_manifest()
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", "utf-8")
    return MANIFEST_PATH


def verify_inputs() -> list[str]:
    """Mismatches between the committed manifest and the files on disk."""
    if not MANIFEST_PATH.exists():
        return ["inputs_manifest.json missing: run `run.py freeze-inputs` at P3"]
    manifest = json.loads(MANIFEST_PATH.read_text("utf-8"))
    problems = []
    for key, digest in manifest.items():
        path = REPO_ROOT / key
        if not path.exists():
            problems.append(f"{key}: in the manifest but missing on disk")
        elif _sha256(path.resolve()) != digest:
            problems.append(f"{key}: hash mismatch (TEST inputs are frozen at P3)")
    try:
        current = set(build_manifest())
        extra = current - set(manifest)
        if extra:
            problems.append(f"unfrozen TEST inputs present: {sorted(extra)[:3]}...")
    except FileNotFoundError as exc:
        problems.append(str(exc))
    return problems
