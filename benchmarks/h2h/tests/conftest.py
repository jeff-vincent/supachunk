"""Harness tests import ``h2h`` from the package directory above."""

from __future__ import annotations

import sys
from pathlib import Path

H2H_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(H2H_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests/: shared support module
