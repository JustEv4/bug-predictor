from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Config:
    """Non-secret defaults; the real artifact is supplied locally at deployment time."""

    MODEL_PATH = Path(
        os.environ.get("BUGPREDICTOR_MODEL_PATH", BACKEND_DIR / "models" / "bug_predictor_pipeline.joblib")
    )
    MANIFEST_PATH = Path(os.environ.get("BUGPREDICTOR_MANIFEST_PATH", BACKEND_DIR / "models" / "model_manifest.json"))
    MAX_SOURCE_BYTES = 2_000_000
    MAX_ARCHIVE_BYTES = 50_000_000
    MAX_CONTENT_LENGTH = 51_000_000
