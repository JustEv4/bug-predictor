from __future__ import annotations

from pathlib import Path

from run import build_app


def test_sqlite_gateway_is_disabled_by_default(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("BUGPREDICTOR_ENABLE_SQLITE_GATEWAY", raising=False)
    monkeypatch.setenv("BUGPREDICTOR_DATABASE", str(tmp_path / "db.sqlite3"))
    monkeypatch.setenv("BUGPREDICTOR_JOBS_DIR", str(tmp_path / "jobs"))

    app = build_app()

    assert app.extensions["analysis_gateway"] is None
    response = app.test_client().post("/api/v1/analyses", json={"filename": "x.py", "source": "pass"})
    assert response.status_code == 503
    assert not (tmp_path / "db.sqlite3").exists()


def test_sqlite_gateway_can_be_enabled_explicitly_for_local_api(monkeypatch, tmp_path: Path):
    database = tmp_path / "shared.sqlite3"
    jobs = tmp_path / "shared-jobs"
    monkeypatch.setenv("BUGPREDICTOR_ENABLE_SQLITE_GATEWAY", "1")
    monkeypatch.setenv("BUGPREDICTOR_DATABASE", str(database))
    monkeypatch.setenv("BUGPREDICTOR_JOBS_DIR", str(jobs))

    app = build_app()
    client = app.test_client()
    accepted = client.post("/api/v1/analyses", json={"filename": "src/x.py", "source": "pass\n"})

    assert accepted.status_code == 202
    analysis_id = accepted.get_json()["analysis_id"]
    assert (jobs / analysis_id / "sources.json").is_file()
    status = client.get(f"/api/v1/analyses/{analysis_id}")
    assert status.status_code == 200
    assert status.get_json()["status"] == "queued"
    assert database.is_file()
