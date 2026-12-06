from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import create_app
from app.errors import APIError
from app.persistence import (
    claim_next_analysis,
    connect,
    fail_analysis,
    heartbeat_analysis,
    initialize_database,
    recover_stale_analyses,
)
from app.sqlite_gateway import SqliteAnalysisGateway
from app.validation import InputError, SourceFile


def gateway_at(tmp_path: Path) -> SqliteAnalysisGateway:
    return SqliteAnalysisGateway(tmp_path / "bugpredictor.sqlite3", tmp_path / "jobs")


def test_submit_atomically_preserves_validated_inert_source(tmp_path: Path):
    gateway = gateway_at(tmp_path)
    accepted = gateway.submit({"filename": "src/example.py", "source": "print('inert')\n"})
    assert accepted["file_count"] == 1
    stored = json.loads((tmp_path / "jobs" / accepted["analysis_id"] / "sources.json").read_text())
    assert stored == {"version": 1, "files": [{"path": "src/example.py", "content": "print('inert')\n"}]}
    assert gateway.get(accepted["analysis_id"])["file_count"] == 1
    assert not list((tmp_path / "jobs").glob("*.tmp"))


def test_github_snapshot_is_stored_as_normalized_inert_sources(tmp_path: Path, monkeypatch):
    gateway = gateway_at(tmp_path)
    seen = []
    monkeypatch.setattr(
        "app.sqlite_gateway.import_github_repository",
        lambda url: seen.append(url) or [SourceFile("repo/src/main.py", "print('inert')\n")],
    )

    accepted = gateway.submit({"github_url": "https://github.com/example/repo"})

    assert seen == ["https://github.com/example/repo"]
    assert accepted["file_count"] == 1
    record = gateway.get(accepted["analysis_id"])
    assert record["input_type"] == "github"
    stored = json.loads((tmp_path / "jobs" / accepted["analysis_id"] / "sources.json").read_text())
    assert stored["files"] == [{"path": "repo/src/main.py", "content": "print('inert')\n"}]


def test_github_import_error_is_controlled_and_does_not_enqueue(tmp_path: Path, monkeypatch):
    gateway = gateway_at(tmp_path)

    def fail_import(_url):
        raise InputError("GITHUB_UNAVAILABLE", "Le dépôt GitHub n’est pas accessible.", 502)

    monkeypatch.setattr("app.sqlite_gateway.import_github_repository", fail_import)
    with pytest.raises(APIError) as error:
        gateway.submit({"github_url": "https://github.com/example/repo"})
    assert error.value.code == "GITHUB_UNAVAILABLE"
    assert error.value.status == 502
    assert gateway.list(limit=20, offset=0)["total"] == 0


def test_submit_list_get_results_and_errors(tmp_path: Path):
    gateway = gateway_at(tmp_path)
    accepted = gateway.submit({"filename": "example.py", "source": "pass\n"})
    assert gateway.list(limit=20, offset=0)["items"][0]["id"] == accepted["analysis_id"]
    pending, status = gateway.results(accepted["analysis_id"])
    assert status == 202 and pending["results"] == []
    with pytest.raises(APIError, match="introuvable"):
        gateway.get("missing")


def test_gateway_startup_reconciles_old_orphaned_job_directory(tmp_path: Path):
    jobs_dir = tmp_path / "jobs"
    orphan = jobs_dir / ".crashed-after-source-rename"
    orphan.mkdir(parents=True)
    old = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
    os.utime(orphan, (old, old))

    SqliteAnalysisGateway(tmp_path / "bugpredictor.sqlite3", jobs_dir)

    assert not orphan.exists()


def test_migration_is_repeatable_for_existing_unversioned_pr_schema(tmp_path: Path):
    path = tmp_path / "existing.sqlite3"
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE analyses(id TEXT PRIMARY KEY,status TEXT NOT NULL,input_type TEXT NOT NULL,"
        "created_at TEXT NOT NULL,updated_at TEXT NOT NULL,finished_at TEXT,file_count INTEGER NOT NULL,"
        "processed_count INTEGER NOT NULL DEFAULT 0,error_code TEXT,error_message TEXT,results_json TEXT); "
        "CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL);"
    )
    db.close()
    initialize_database(path)
    initialize_database(path)
    db = connect(path)
    try:
        assert {row[1] for row in db.execute("PRAGMA table_info(analyses)")} >= {"lease_token", "lease_expires_at"}
        assert db.execute("SELECT version FROM schema_migrations").fetchall()[0][0] == 1
    finally:
        db.close()


def test_live_long_running_worker_is_not_requeued_and_stale_token_is_fenced(tmp_path: Path):
    gateway = gateway_at(tmp_path)
    path = tmp_path / "bugpredictor.sqlite3"
    gateway.submit({"filename": "x.py", "source": "pass"})
    claim = claim_next_analysis(path, lease_seconds=7200)
    assert claim is not None
    analysis_id, token = claim
    # A second worker cannot claim the same job while the first lease is live.
    assert claim_next_analysis(path) is None
    later = datetime.now(UTC) + timedelta(seconds=5000)
    assert heartbeat_analysis(path, analysis_id, token, lease_seconds=7200)
    assert recover_stale_analyses(path, now=later) == 0
    db = connect(path)
    try:
        db.execute(
            "UPDATE analyses SET lease_expires_at=? WHERE id=?",
            ((later - timedelta(seconds=1)).isoformat(), analysis_id),
        )
    finally:
        db.close()
    assert recover_stale_analyses(path, now=later) == 1
    replacement = claim_next_analysis(path)
    assert replacement and replacement[0] == analysis_id and replacement[1] != token
    assert not heartbeat_analysis(path, analysis_id, token)
    assert not fail_analysis(path, analysis_id, "STALE", "obsolete", token)


def test_routes_use_gateway_only_when_explicitly_injected(tmp_path: Path, monkeypatch):
    unconfigured = create_app({"TESTING": True}).test_client()
    assert unconfigured.post("/api/v1/analyses", json={"filename": "x.py", "source": "pass"}).status_code == 503
    gateway = gateway_at(tmp_path)
    client = create_app({"TESTING": True, "ANALYSIS_GATEWAY": gateway}).test_client()
    response = client.post("/api/v1/analyses", json={"filename": "x.py", "source": "pass"})
    assert response.status_code == 202
    assert (tmp_path / "jobs" / response.get_json()["analysis_id"] / "sources.json").exists()
    monkeypatch.setattr(
        "app.sqlite_gateway.import_github_repository",
        lambda _url: [SourceFile("repo/x.py", "pass\n")],
    )
    github = client.post("/api/v1/analyses", json={"github_url": "https://github.com/example/repo"})
    assert github.status_code == 202
    github_id = github.get_json()["analysis_id"]
    assert gateway.get(github_id)["input_type"] == "github"



def test_api_sqlite_submission_remains_queued_without_a_worker(tmp_path: Path):
    gateway = gateway_at(tmp_path)
    client = create_app({"TESTING": True, "ANALYSIS_GATEWAY": gateway}).test_client()
    source = "print('inert source')\n"

    submitted = client.post(
        "/api/v1/analyses", json={"filename": "src/example.py", "source": source}
    )

    assert submitted.status_code == 202
    analysis_id = submitted.get_json()["analysis_id"]
    detail = client.get(f"/api/v1/analyses/{analysis_id}")
    assert detail.status_code == 200
    assert detail.get_json()["status"] == "queued"
    results = client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert results.status_code == 202
    assert results.get_json()["results"] == []

    persisted = json.loads((tmp_path / "jobs" / analysis_id / "sources.json").read_text())
    assert persisted["files"] == [{"path": "src/example.py", "content": source}]
