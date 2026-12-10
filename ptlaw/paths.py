"""Where things live. Raw downloads and the database stay outside Git."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("PTLAW_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw" / "dre"
BUILD_DIR = Path(os.environ.get("PTLAW_BUILD_DIR", ROOT / "build"))
DB_PATH = BUILD_DIR / "ptlaw.sqlite"

DATASETS_DIR = ROOT / "datasets"
MANIFESTS_DIR = DATASETS_DIR / "manifests"
SNAPSHOTS_DIR = DATASETS_DIR / "snapshots"
FIXTURES_DIR = DATASETS_DIR / "fixtures"
SCHEMAS_DIR = ROOT / "schemas"
REPORTS_DIR = ROOT / "reports"
LEAN_DIR = ROOT / "verification" / "PtLaw"
