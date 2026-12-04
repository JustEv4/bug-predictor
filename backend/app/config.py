from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Config:
    DATA_DIR = Path(os.environ.get("BUGPREDICTOR_DATA_DIR", BACKEND_DIR / ".data"))
    DATABASE_PATH = Path(os.environ.get("BUGPREDICTOR_DATABASE", DATA_DIR / "bugpredictor.sqlite3"))
    JOBS_DIR = DATA_DIR / "jobs"
    MODEL_PATH = BACKEND_DIR / "models" / "bug_predictor_pipeline.joblib"
    MANIFEST_PATH = BACKEND_DIR / "models" / "model_manifest.json"

    MAX_SOURCE_BYTES = 2_000_000
    MAX_ARCHIVE_BYTES = 50_000_000
    MAX_PY_FILES = 500
    MAX_ZIP_ENTRIES = 5_000
    MAX_TOTAL_UNCOMPRESSED_BYTES = 100_000_000
    MAX_COMPRESSION_RATIO = 200
    MAX_REQUEST_BYTES = MAX_ARCHIVE_BYTES + 1_000_000
    WORKER_BATCH_SIZE = 50
    HISTORY_RETENTION_DAYS = 30
