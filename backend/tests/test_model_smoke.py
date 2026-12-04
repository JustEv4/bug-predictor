from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from app import create_app, validation
from app.ml_service import ModelService
from app.worker import AnalysisWorker

BACKEND_DIR = Path(__file__).resolve().parents[1]
MODEL_PATH = BACKEND_DIR / "models" / "bug_predictor_pipeline.joblib"
MANIFEST_PATH = BACKEND_DIR / "models" / "model_manifest.json"

pytestmark = pytest.mark.skipif(
    not MODEL_PATH.is_file(),
    reason="Le modèle approuvé est provisionné localement et n’est pas versionné dans Git.",
)


@pytest.fixture(scope="module")
def model_service():
    return ModelService(MODEL_PATH, MANIFEST_PATH)


def make_zip() -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("src/zip_sample.py", "def zip_sample(value):\n    return value is not None\n")
    return buffer.getvalue()


@pytest.mark.parametrize("input_mode", ["python_file", "pasted_code", "zip", "github_snapshot"])
def test_real_model_end_to_end_for_each_input_mode(tmp_path, input_mode, model_service, monkeypatch):
    data_dir = tmp_path / "data"
    app = create_app(
        {
            "TESTING": True,
            "DATA_DIR": data_dir,
            "DATABASE_PATH": data_dir / "smoke.sqlite3",
            "JOBS_DIR": data_dir / "jobs",
            "MODEL_PATH": MODEL_PATH,
            "MANIFEST_PATH": MANIFEST_PATH,
            "MAX_CONTENT_LENGTH": 51_000_000,
        }
    )
    client = app.test_client()
    source = b"def safe(value):\n    return value is not None\n"
    if input_mode == "python_file":
        response = client.post(
            "/api/v1/analyses",
            data={"file": (BytesIO(source), "uploaded.py")},
            content_type="multipart/form-data",
        )
        expected_file = "uploaded.py"
    elif input_mode == "pasted_code":
        response = client.post(
            "/api/v1/analyses",
            json={"filename": "pasted.py", "source": source.decode("utf-8")},
        )
        expected_file = "pasted.py"
    elif input_mode == "zip":
        response = client.post(
            "/api/v1/analyses",
            data={"file": (BytesIO(make_zip()), "project.zip")},
            content_type="multipart/form-data",
        )
        expected_file = "src/zip_sample.py"
    else:
        monkeypatch.setattr(validation, "_download_github_snapshot", lambda _url, _config: make_zip())
        response = client.post("/api/v1/analyses", json={"github_url": "https://github.com/example/repo"})
        expected_file = "src/zip_sample.py"

    assert response.status_code == 202
    analysis_id = response.get_json()["analysis_id"]
    worker = AnalysisWorker(app.config["DATABASE_PATH"], app.config["JOBS_DIR"], model_service)
    assert worker.run_once() is True
    detail = client.get(f"/api/v1/analyses/{analysis_id}").get_json()
    assert detail["status"] == "succeeded"
    expected_input_type = {"python_file": "python_files", "pasted_code": "code"}.get(input_mode, input_mode)
    assert detail["input_type"] == expected_input_type
    assert [result["file_id"] for result in detail["results"]] == [expected_file]
    scores = [result["risk_score"] for result in detail["results"]]
    assert scores == sorted(scores, reverse=True)
    assert all(math.isfinite(score) and 0 <= score <= 1 for score in scores)
    assert "source" not in detail
    assert not (Path(app.config["JOBS_DIR"]) / analysis_id).exists()
