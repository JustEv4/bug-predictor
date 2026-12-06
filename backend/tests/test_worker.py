from __future__ import annotations

import json
from pathlib import Path

from app.persistence import connect, get_analysis
from app.sqlite_gateway import SqliteAnalysisGateway
from app.worker import process_one


def _gateway(tmp_path: Path) -> SqliteAnalysisGateway:
    return SqliteAnalysisGateway(tmp_path / "db.sqlite3", tmp_path / "jobs")


def test_worker_claims_scores_and_publishes_one_job(tmp_path: Path):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "src/example.py", "source": "# inert source\npass\n"})
    seen = []

    def scorer(path: str, source: str) -> dict:
        seen.append((path, source))
        return {
            "file_id": path,
            "risk_score": 0.75,
            "score_kind": "test-only deterministic score",
            "warning": "test fixture",
        }

    assert process_one(tmp_path / "db.sqlite3", tmp_path / "jobs", scorer=scorer) == accepted["analysis_id"]
    assert seen == [("src/example.py", "# inert source\npass\n")]
    record = gateway.get(accepted["analysis_id"])
    assert record["status"] == "succeeded"
    assert record["processed_count"] == 1
    assert record["results"][0]["risk_score"] == 0.75
    assert process_one(tmp_path / "db.sqlite3", tmp_path / "jobs", scorer=scorer) is None


def test_worker_never_executes_submitted_source(tmp_path: Path):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "danger.py", "source": "raise RuntimeError('must stay inert')"})
    observed = []

    def inspect_source(path: str, source: str) -> dict:
        observed.append(source)
        return {"file_id": path, "risk_score": 0.1}

    process_one(tmp_path / "db.sqlite3", tmp_path / "jobs", scorer=inspect_source)

    assert observed == ["raise RuntimeError('must stay inert')"]
    assert gateway.get(accepted["analysis_id"])["status"] == "succeeded"


def test_worker_fails_closed_when_job_bundle_is_corrupt(tmp_path: Path):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "x.py", "source": "pass"})
    source_file = tmp_path / "jobs" / accepted["analysis_id"] / "sources.json"
    source_file.write_text(json.dumps({"version": 99, "files": []}), encoding="utf-8")

    process_one(tmp_path / "db.sqlite3", tmp_path / "jobs", scorer=lambda *_: {})

    record = gateway.get(accepted["analysis_id"])
    assert record["status"] == "failed"
    assert record["error_code"] == "INVALID_JOB_INPUT"
    assert record.get("results") in (None, [])


def test_worker_failure_does_not_publish_partial_results(tmp_path: Path):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "x.py", "source": "pass"})

    def fail_score(_path: str, _source: str) -> dict:
        raise ValueError("sensitive/internal failure detail")

    process_one(tmp_path / "db.sqlite3", tmp_path / "jobs", scorer=fail_score)

    record = get_analysis(tmp_path / "db.sqlite3", accepted["analysis_id"])
    assert record["status"] == "failed"
    assert record["error_code"] == "SCORING_FAILED"
    assert record["error_message"] == "Le calcul du score a échoué."
    assert record["results_json"] is None
    assert "sensitive" not in record["error_message"]


def test_worker_rejects_result_for_wrong_file_path(tmp_path: Path):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "x.py", "source": "pass"})

    process_one(
        tmp_path / "db.sqlite3",
        tmp_path / "jobs",
        scorer=lambda *_: {"file_id": "other.py", "risk_score": 0.5},
    )

    record = get_analysis(tmp_path / "db.sqlite3", accepted["analysis_id"])
    assert record["status"] == "failed"
    assert record["error_code"] == "SCORING_FAILED"


def test_worker_fails_job_when_approved_model_is_unavailable(tmp_path: Path, monkeypatch):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "x.py", "source": "pass"})
    import app.worker as worker

    def unavailable_model():
        raise RuntimeError("private model path or checksum detail")

    monkeypatch.setattr(worker.inference, "_load_contract", unavailable_model)
    process_one(tmp_path / "db.sqlite3", tmp_path / "jobs")

    record = get_analysis(tmp_path / "db.sqlite3", accepted["analysis_id"])
    assert record["status"] == "failed"
    assert record["error_code"] == "MODEL_UNAVAILABLE"
    assert record["error_message"] == "Le modèle approuvé est indisponible; aucun résultat n’a été produit."
    assert record["results_json"] is None


def test_worker_uses_the_fencing_token_for_completion(tmp_path: Path, monkeypatch):
    gateway = _gateway(tmp_path)
    accepted = gateway.submit({"filename": "x.py", "source": "pass"})
    import app.worker as worker

    monkeypatch.setattr(worker, "finish_analysis", lambda *_args: False)
    process_one(
        tmp_path / "db.sqlite3",
        tmp_path / "jobs",
        scorer=lambda path, _source: {"file_id": path, "risk_score": 0.2},
    )
    record = get_analysis(tmp_path / "db.sqlite3", accepted["analysis_id"])
    assert record["status"] == "processing"


def test_worker_does_not_create_any_result_for_an_empty_queue(tmp_path: Path):
    _gateway(tmp_path)
    assert process_one(tmp_path / "db.sqlite3", tmp_path / "jobs", scorer=lambda *_: {}) is None
    db = connect(tmp_path / "db.sqlite3")
    try:
        assert db.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0
    finally:
        db.close()
