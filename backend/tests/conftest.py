"""Test setup: every test session uses its own data folder and database."""

import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="specpilot-test-")
os.environ["SPECPILOT_DATA_DIR"] = _tmp
os.environ["SPECPILOT_ALLOW_LOCAL_REPOS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "demo"
