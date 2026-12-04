from __future__ import annotations

from pathlib import Path

import pytest

from app.errors import APIError
from app.persistence import connect, fail_analysis
from app.sqlite_gateway import SqliteAnalysisGateway


def test_submit_list_get_and_pending_results_are_contract_shaped(tmp_path: Path):
    gateway = SqliteAnalysisGateway(tmp_path / "bugpredictor.sqlite3")
    accepted = gateway.submit({"filename": "example.py", "source": "pass\n"})
    assert accepted["status"] == "queued"
    assert accepted["file_count"] == 1

    listed = gateway.list(limit=20, offset=0)
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == accepted["analysis_id"]
    assert listed["items"][0]["status"] == "queued"

    detail = gateway.get(accepted["analysis_id"])
    assert detail["input_type"] == "source"
    assert detail["processed_count"] == 0
    pending, status = gateway.results(accepted["analysis_id"])
    assert status == 202
    assert pending["results"] == []


def test_github_submission_is_recorded_as_distinct_input_type(tmp_path: Path):
    gateway = SqliteAnalysisGateway(tmp_path / "bugpredictor.sqlite3")
    accepted = gateway.submit({"github_url": "https://github.com/example/project"})
    assert gateway.get(accepted["analysis_id"])["input_type"] == "github_snapshot"


def test_missing_and_running_analysis_errors_are_stable(tmp_path: Path):
    gateway = SqliteAnalysisGateway(tmp_path / "bugpredictor.sqlite3")
    with pytest.raises(APIError, match="introuvable") as missing:
        gateway.get("missing")
    assert missing.value.code == "ANALYSIS_NOT_FOUND"

    accepted = gateway.submit({"filename": "example.py", "source": "pass\n"})
    db = connect(tmp_path / "bugpredictor.sqlite3")
    try:
        db.execute("UPDATE analyses SET status='processing' WHERE id=?", (accepted["analysis_id"],))
    finally:
        db.close()
    with pytest.raises(APIError) as running:
        gateway.delete(accepted["analysis_id"])
    assert running.value.code == "ANALYSIS_RUNNING"


def test_failed_analysis_results_use_safe_error_envelope(tmp_path: Path):
    path = tmp_path / "bugpredictor.sqlite3"
    gateway = SqliteAnalysisGateway(path)
    accepted = gateway.submit({"filename": "example.py", "source": "pass\n"})
    fail_analysis(path, accepted["analysis_id"], "MODEL_UNAVAILABLE", "Modèle absent")
    with pytest.raises(APIError) as failed:
        gateway.results(accepted["analysis_id"])
    assert failed.value.code == "MODEL_UNAVAILABLE"
    assert failed.value.status == 409
