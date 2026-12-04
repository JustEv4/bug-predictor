from __future__ import annotations

import json
import stat
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from app import create_app, validation
from app.ml_service import ModelService, ModelUnavailable
from app.persistence import (
    cleanup_expired_analyses,
    connect,
    fail_analysis,
    get_analysis,
    recover_stale_analyses,
    set_setting,
)
from app.validation import InputError, _download_github_snapshot
from app.worker import AnalysisWorker


@pytest.fixture
def app(tmp_path: Path):
    data_dir = tmp_path / "data"
    app = create_app(
        {
            "TESTING": True,
            "DATA_DIR": data_dir,
            "DATABASE_PATH": data_dir / "test.sqlite3",
            "JOBS_DIR": data_dir / "jobs",
            "MODEL_PATH": tmp_path / "missing.joblib",
            "MANIFEST_PATH": tmp_path / "missing.json",
            "MAX_CONTENT_LENGTH": 51_000_000,
        }
    )
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


def test_health_and_http_errors_are_not_internal_errors(client):
    health = client.get("/health")
    assert health.get_json()["status"] == "ok"
    assert health.get_json()["request_id"] == health.headers["X-Request-ID"]
    missing = client.get("/missing-route")
    assert missing.status_code == 404
    assert missing.get_json()["error"]["code"] == "HTTP_404"
    method = client.put("/health")
    assert method.status_code == 405
    assert method.get_json()["error"]["code"] == "HTTP_405"


def test_model_missing_is_reported_and_evaluation_remains_provisional(client):
    response = client.get("/api/v1/model")
    assert response.status_code == 503
    assert response.get_json()["available"] is False
    report = client.get("/api/v1/evaluation").get_json()
    assert report["status"] == "provisional_review_required"
    assert report["review_conflict"]["bug25"] == "HOLD_REVIEW_REQUIRED"
    assert report["review_conflict"]["reported_overlap_exact_contents"] == 98


def test_submit_code_persists_metadata_but_not_results_until_worker(client, app):
    response = client.post(
        "/api/v1/analyses",
        json={"filename": "tiny.py", "source": "def f(): return 1\n"},
    )
    assert response.status_code == 202
    payload = response.get_json()
    analysis_id = payload["analysis_id"]
    assert payload["status"] == "queued"
    job_dir = Path(app.config["JOBS_DIR"]) / analysis_id
    assert (job_dir / "tiny.py").read_text(encoding="utf-8") == "def f(): return 1\n"
    detail = client.get(f"/api/v1/analyses/{analysis_id}").get_json()
    assert detail["status"] == "queued"
    assert "results" not in detail
    assert client.get("/api/v1/analyses").get_json()["total"] == 1


def test_empty_code_is_rejected(client):
    response = client.post("/api/v1/analyses", json={"filename": "x.py", "source": "  \n"})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "EMPTY_SOURCE"


def test_zip_path_traversal_is_rejected(client):
    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w") as archive:
        archive.writestr("../outside.py", "print('no')\n")
    response = client.post(
        "/api/v1/analyses",
        data={"file": (BytesIO(archive_buffer.getvalue()), "sample.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "UNSAFE_ARCHIVE_PATH"


def _zip_with(name: str, content: bytes, *, symlink: bool = False) -> bytes:
    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w") as archive:
        info = ZipInfo(name)
        info.compress_type = ZIP_DEFLATED
        if symlink:
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, content)
    return archive_buffer.getvalue()


@pytest.mark.parametrize(
    ("archive_bytes", "expected_code"),
    [
        (b"not a zip file", "INVALID_ZIP"),
        (_zip_with("bad.py", b"\xff\xfe"), "INVALID_ENCODING"),
        (_zip_with("empty.py", b"  \n"), "EMPTY_SOURCE"),
        (_zip_with("link.py", b"target.py", symlink=True), "UNSAFE_ARCHIVE_ENTRY"),
        (_zip_with("bomb.py", b"0" * 150_000), "ZIP_BOMB_SUSPECTED"),
    ],
)
def test_invalid_and_hostile_zip_cases_are_rejected(client, archive_bytes, expected_code):
    response = client.post(
        "/api/v1/analyses",
        data={"file": (BytesIO(archive_bytes), "sample.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == expected_code


def test_zip_total_expanded_bytes_limit_is_enforced(client, app):
    app.config["MAX_TOTAL_UNCOMPRESSED_BYTES"] = 5
    response = client.post(
        "/api/v1/analyses",
        data={"file": (BytesIO(_zip_with("large.py", b"123456")), "sample.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "ZIP_EXPANDED_TOO_LARGE"


def test_zip_entry_count_limit_is_enforced(client, app):
    app.config["MAX_ZIP_ENTRIES"] = 2
    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w") as archive:
        archive.writestr("a.py", "pass\n")
        archive.writestr("b.txt", "ignored\n")
        archive.writestr("c.txt", "ignored\n")
    response = client.post(
        "/api/v1/analyses",
        data={"file": (BytesIO(archive_buffer.getvalue()), "sample.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "TOO_MANY_ARCHIVE_ENTRIES"


def test_unimplemented_zip_compression_is_a_controlled_error(client, monkeypatch):
    archive_bytes = _zip_with("code.py", b"pass\n")

    def unsupported(*_args, **_kwargs):
        raise NotImplementedError("unsupported compression method")

    monkeypatch.setattr(ZipFile, "open", unsupported)
    response = client.post(
        "/api/v1/analyses",
        data={"file": (BytesIO(archive_bytes), "sample.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "INVALID_ZIP"


def test_valid_zip_sources_are_accepted_and_normalized(client, app):
    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w") as archive:
        archive.writestr("project/a.py", "print('a')\n")
        archive.writestr("project/b.py", "print('b')\n")
    response = client.post(
        "/api/v1/analyses",
        data={"file": (BytesIO(archive_buffer.getvalue()), "sample.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 202
    payload = response.get_json()
    assert payload["file_count"] == 2
    job_dir = Path(app.config["JOBS_DIR"]) / payload["analysis_id"]
    assert (job_dir / "project/a.py").is_file()
    assert (job_dir / "project/b.py").is_file()


def test_source_byte_limit_is_enforced(client, app):
    app.config["MAX_SOURCE_BYTES"] = 4
    response = client.post("/api/v1/analyses", json={"filename": "large.py", "source": "print(1)"})
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "SOURCE_TOO_LARGE"


def test_configured_global_request_limit_is_enforced(client, app):
    app.config["MAX_CONTENT_LENGTH"] = 32
    response = client.post("/api/v1/analyses", data=b"x" * 64, content_type="application/json")
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "REQUEST_TOO_LARGE"


def test_github_import_rejects_non_https_or_non_github_hosts(app):
    with app.app_context():
        with pytest.raises(InputError) as error:
            _download_github_snapshot("http://127.0.0.1/private.zip", app.config)
    assert error.value.code == "GITHUB_URL_FORBIDDEN"


def test_github_import_rejects_malformed_port_without_500(app):
    with app.app_context(), pytest.raises(InputError) as error:
        validation._download_github_snapshot("https://github.com:invalid/owner/repo", app.config)
    assert error.value.code == "INVALID_GITHUB_URL"


def test_github_import_blocks_redirect_to_private_host(app, monkeypatch):
    calls = []
    monkeypatch.setattr(
        validation,
        "_safe_https_get",
        lambda url, _hosts, _size: (
            calls.append(url) or 302,
            {"location": "https://127.0.0.1/internal.zip"},
            b"",
        ),
    )
    with app.app_context(), pytest.raises(InputError) as error:
        validation._download_github_snapshot(
            "https://github.com/owner/repo/archive/main.zip", app.config
        )
    assert error.value.code == "GITHUB_URL_FORBIDDEN"
    assert len(calls) == 1


def test_github_repository_url_resolves_default_branch_and_downloads_snapshot(app, monkeypatch):
    archive_bytes = b"zip bytes"
    calls = []
    def fake_get(url, allowed_hosts, _max_bytes):
        calls.append(url)
        assert url.split("/")[2] in allowed_hosts
        return (200, {}, b'{"default_branch":"main"}') if "api.github.com" in url else (200, {}, archive_bytes)

    monkeypatch.setattr(validation, "_safe_https_get", fake_get)
    with app.app_context():
        result = validation._download_github_snapshot("https://github.com/example/project", app.config)
    assert result == archive_bytes
    assert "api.github.com" in calls[0]
    assert calls[1] == "https://codeload.github.com/example/project/zip/refs/heads/main"


def test_github_unavailable_is_a_controlled_input_error(app, monkeypatch):
    monkeypatch.setattr(validation, "_resolve_public_host", lambda _host: ["93.184.216.34"])

    def fail_connect(*_args, **_kwargs):
        raise TimeoutError("fixture timeout")

    monkeypatch.setattr(validation.socket, "create_connection", fail_connect)
    with app.app_context(), pytest.raises(InputError) as error:
        validation._download_github_snapshot("https://github.com/owner/repo/archive/main.zip", app.config)
    assert error.value.code == "GITHUB_UNAVAILABLE"


def test_model_checksum_is_checked_before_joblib_deserialization(tmp_path):
    artifact = tmp_path / "untrusted.joblib"
    manifest = tmp_path / "manifest.json"
    artifact.write_bytes(b"not a trusted model")
    manifest.write_text(json.dumps({"artifact_sha256": "0" * 64}), encoding="utf-8")
    service = ModelService(artifact, manifest)
    assert service.status()["reason"] == "artifact_checksum_mismatch"
    with pytest.raises(ModelUnavailable):
        service.score_many([("input.py", "pass\n")])


@pytest.mark.parametrize("manifest_text", [None, "{not-json"])
def test_model_manifest_missing_or_invalid_is_reported(tmp_path, manifest_text):
    artifact = tmp_path / "model.joblib"
    manifest = tmp_path / "manifest.json"
    artifact.write_bytes(b"not loaded")
    if manifest_text is not None:
        manifest.write_text(manifest_text, encoding="utf-8")
    status = ModelService(artifact, manifest).status()
    assert status["available"] is False
    assert status["reason"] in {"model_or_manifest_missing", "manifest_invalid"}


def test_settings_persist_and_validate(client):
    settings = client.get("/api/v1/settings").get_json()
    assert settings["history_retention_days"] == 30
    assert settings["limits"]["zip_entries"] == 5_000
    assert (
        client.patch("/api/v1/settings", json={"history_retention_days": 90}).get_json()["history_retention_days"] == 90
    )
    assert client.get("/api/v1/settings").get_json()["history_retention_days"] == 90
    assert client.patch("/api/v1/settings", json={"history_retention_days": 0}).status_code == 400


def test_worker_scores_and_cleans_temporary_source(client, app):
    response = client.post("/api/v1/analyses", json={"filename": "sample.py", "source": "print(42)\n"})
    analysis_id = response.get_json()["analysis_id"]

    class FakeModel:
        def score_many(self, sources):
            return [
                {
                    "file_id": name,
                    "risk_score": 0.37,
                    "score_kind": "non-calibrated historical file-level defect association score",
                    "risk_class": "historical_risk_lower",
                    "threshold": 0.4165,
                    "warning": "not a calibrated probability",
                }
                for name, _content in sources
            ]

    worker = AnalysisWorker(app.config["DATABASE_PATH"], app.config["JOBS_DIR"], FakeModel())
    assert worker.run_once() is True
    result = client.get(f"/api/v1/analyses/{analysis_id}").get_json()
    assert result["status"] == "succeeded"
    assert result["results"][0]["file_id"] == "sample.py"
    assert result["results"][0]["risk_score"] == pytest.approx(0.37)
    assert not (Path(app.config["JOBS_DIR"]) / analysis_id).exists()


def test_worker_sorts_file_results_by_descending_score(client, app):
    response = client.post(
        "/api/v1/analyses",
        data={
            "files": [
                (BytesIO(b"pass\n"), "lower.py"),
                (BytesIO(b"raise RuntimeError()\n"), "higher.py"),
            ]
        },
        content_type="multipart/form-data",
    )
    analysis_id = response.get_json()["analysis_id"]

    class OrderedFakeModel:
        def score_many(self, sources):
            return [
                {
                    "file_id": filename,
                    "risk_score": {"lower.py": 0.12, "higher.py": 0.88}[filename],
                    "score_kind": "test-only",
                    "risk_class": None,
                    "threshold": None,
                    "warning": "test-only",
                }
                for filename, _content in sources
            ]

    worker = AnalysisWorker(app.config["DATABASE_PATH"], app.config["JOBS_DIR"], OrderedFakeModel())
    assert worker.run_once() is True
    results = client.get(f"/api/v1/analyses/{analysis_id}").get_json()["results"]
    assert [item["file_id"] for item in results] == ["higher.py", "lower.py"]


def test_history_delete_removes_analysis(client):
    response = client.post("/api/v1/analyses", json={"filename": "delete.py", "source": "pass\n"})
    analysis_id = response.get_json()["analysis_id"]
    deleted = client.delete(f"/api/v1/analyses/{analysis_id}").get_json()
    assert deleted["deleted"] is True
    assert deleted["request_id"]
    assert client.get(f"/api/v1/analyses/{analysis_id}").status_code == 404


def test_retention_cleanup_and_stale_worker_recovery(app, client):
    response = client.post("/api/v1/analyses", json={"filename": "old.py", "source": "pass\n"})
    analysis_id = response.get_json()["analysis_id"]
    from app.persistence import claim_next_analysis

    db_path = app.config["DATABASE_PATH"]
    jobs_dir = Path(app.config["JOBS_DIR"])
    assert claim_next_analysis(db_path) == analysis_id
    old = datetime.now(UTC) - timedelta(days=3)
    db = connect(db_path)
    try:
        db.execute(
            "UPDATE analyses SET updated_at=?,finished_at=? WHERE id=?", (old.isoformat(), old.isoformat(), analysis_id)
        )
    finally:
        db.close()
    assert recover_stale_analyses(db_path, stale_after=timedelta(days=1)) == 1
    assert get_analysis(db_path, analysis_id)["status"] == "queued"
    assert claim_next_analysis(db_path) == analysis_id
    fail_analysis(db_path, analysis_id, "TEST", "expired fixture")
    db = connect(db_path)
    try:
        db.execute("UPDATE analyses SET finished_at=? WHERE id=?", (old.isoformat(), analysis_id))
    finally:
        db.close()
    set_setting(db_path, "history_retention_days", "1")
    assert cleanup_expired_analyses(db_path, jobs_dir) == 1
    assert get_analysis(db_path, analysis_id) is None
