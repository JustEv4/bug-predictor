from __future__ import annotations

import io
import zipfile
from uuid import UUID

import pytest

from app import create_app
from app.errors import APIError


class FakeGateway:
    def __init__(self):
        self.submissions = []

    def submit(self, payload):
        assert "filename" in payload or "github_url" in payload or "sources" in payload
        self.submissions.append(payload)
        return {
            "analysis_id": "5bd3f64c-e7ca-4e62-8cc7-c0206d0b63b9",
            "status": "queued",
            "file_count": len(payload["sources"]) if "sources" in payload else 1,
            "message": "Analyse acceptée.",
        }

    def list(self, *, limit, offset):
        return {"items": [], "total": 0, "limit": limit, "offset": offset}

    def get(self, analysis_id):
        if analysis_id != "5bd3f64c-e7ca-4e62-8cc7-c0206d0b63b9":
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        return {
            "id": analysis_id,
            "status": "queued",
            "input_type": "source",
            "created_at": "2026-12-03T00:00:00Z",
            "updated_at": "2026-12-03T00:00:00Z",
            "finished_at": None,
            "file_count": 1,
            "processed_count": 0,
            "error_code": None,
            "error_message": None,
        }

    def results(self, analysis_id):
        if analysis_id != "5bd3f64c-e7ca-4e62-8cc7-c0206d0b63b9":
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        return ({"analysis_id": analysis_id, "status": "queued", "results": []}, 202)

    def delete(self, analysis_id):
        if analysis_id != "5bd3f64c-e7ca-4e62-8cc7-c0206d0b63b9":
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        return {"deleted": True}


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "ANALYSIS_GATEWAY": FakeGateway()})
    return app.test_client()


def assert_request_id(response):
    payload = response.get_json()
    assert payload["request_id"] == response.headers["X-Request-ID"]
    assert len(payload["request_id"]) == 32
    return payload


def test_health_has_server_owned_request_id(client):
    response = client.get("/health", headers={"X-Request-ID": "caller-controlled"})
    payload = assert_request_id(response)
    assert payload["status"] == "ok"
    assert payload["service"] == "bugpredictor-api"
    assert payload["request_id"] != "caller-controlled"


def test_http_errors_use_the_same_json_envelope(client):
    missing = client.get("/not-a-route")
    assert missing.status_code == 404
    assert assert_request_id(missing)["error"]["code"] == "HTTP_404"

    wrong_method = client.put("/health")
    assert wrong_method.status_code == 405
    assert assert_request_id(wrong_method)["error"]["code"] == "HTTP_405"


def test_unexpected_exception_does_not_leak_internal_details():
    class BrokenGateway:
        def submit(self, _payload):
            raise RuntimeError("internal-token=do-not-return-this")

    client = create_app({"TESTING": True, "ANALYSIS_GATEWAY": BrokenGateway()}).test_client()
    response = client.post("/api/v1/analyses", json={"filename": "tiny.py", "source": "pass"})

    assert response.status_code == 500
    payload = assert_request_id(response)
    assert payload["error"] == {
        "code": "INTERNAL_ERROR",
        "message": "Une erreur inattendue est survenue.",
    }
    assert "internal-token" not in response.get_data(as_text=True)


def test_submission_contract_delegates_to_injected_gateway(client):
    response = client.post("/api/v1/analyses", json={"filename": "tiny.py", "source": "print(1)\n"})
    payload = assert_request_id(response)
    assert response.status_code == 202
    assert UUID(payload["analysis_id"])
    assert payload["status"] == "queued"
    assert payload["file_count"] == 1


def test_valid_public_github_repository_url_is_accepted(client):
    response = client.post("/api/v1/analyses", json={"github_url": "https://github.com/example/project"})
    assert response.status_code == 202
    assert_request_id(response)


def zip_payload(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            archive.writestr(name, content)
    return buffer.getvalue()


def test_zip_upload_extracts_only_validated_python_text_for_gateway():
    gateway = FakeGateway()
    client = create_app({"TESTING": True, "ANALYSIS_GATEWAY": gateway}).test_client()
    archive = zip_payload([("project/src/main.py", "print('safe text')\n"), ("README.md", "ignored")])

    response = client.post(
        "/api/v1/analyses",
        data={"archive": (io.BytesIO(archive), "project.zip")},
        content_type="multipart/form-data",
    )

    payload = assert_request_id(response)
    assert response.status_code == 202
    assert payload["file_count"] == 1
    assert gateway.submissions == [
        {
            "input_type": "zip",
            "sources": [{"path": "project/src/main.py", "content": "print('safe text')\n"}],
        }
    ]


def test_zip_upload_rejects_non_zip_filename_and_invalid_archive():
    client = create_app({"TESTING": True, "ANALYSIS_GATEWAY": FakeGateway()}).test_client()
    wrong_extension = client.post(
        "/api/v1/analyses",
        data={"archive": (io.BytesIO(b"not a zip"), "project.py")},
        content_type="multipart/form-data",
    )
    assert wrong_extension.status_code == 400
    assert assert_request_id(wrong_extension)["error"]["code"] == "INVALID_ARCHIVE_UPLOAD"

    invalid_archive = client.post(
        "/api/v1/analyses",
        data={"archive": (io.BytesIO(b"not a zip"), "project.zip")},
        content_type="multipart/form-data",
    )
    assert invalid_archive.status_code == 400
    assert assert_request_id(invalid_archive)["error"]["code"] == "INVALID_ZIP"


def test_zip_upload_enforces_configured_archive_size_limit():
    archive = zip_payload([("main.py", "pass\n")])
    client = create_app(
        {"TESTING": True, "ANALYSIS_GATEWAY": FakeGateway(), "MAX_ARCHIVE_BYTES": len(archive) - 1}
    ).test_client()

    response = client.post(
        "/api/v1/analyses",
        data={"archive": (io.BytesIO(archive), "project.zip")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 413
    assert assert_request_id(response)["error"]["code"] == "ARCHIVE_TOO_LARGE"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"source": "print(1)"}, "INVALID_ANALYSIS_REQUEST"),
        ({"filename": "tiny.py", "source": 42}, "INVALID_ANALYSIS_REQUEST"),
        ({"filename": "tiny.py", "source": "  \n"}, "EMPTY_SOURCE"),
        ({"filename": "../tiny.py", "source": "pass"}, "INVALID_FILENAME"),
        ({"filename": "tiny.txt", "source": "pass"}, "INVALID_FILENAME"),
        ({"filename": "a" * 241 + ".py", "source": "pass"}, "INVALID_FILENAME"),
        ({"github_url": "http://github.com/a/b"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://127.0.0.1/a/b"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com.evil.example/a/b"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://user:pass@github.com/a/b"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com:444/a/b"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com:443/a/b"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com/a/b?download=1"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com/a b/c d"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com/a/b////"}, "INVALID_GITHUB_URL"),
        ({"github_url": "https://github.com/a//b"}, "INVALID_GITHUB_URL"),
        ({"source": "x", "filename": "x.py", "github_url": "https://github.com/a/b"}, "INVALID_ANALYSIS_REQUEST"),
    ],
)
def test_submission_rejects_malformed_contract_shapes(client, body, code):
    response = client.post("/api/v1/analyses", json=body)
    assert response.status_code == 400
    assert assert_request_id(response)["error"]["code"] == code


def test_submission_rejects_source_over_limit(client):
    response = client.post("/api/v1/analyses", json={"filename": "tiny.py", "source": "x" * 2_000_001})
    assert response.status_code == 413
    assert assert_request_id(response)["error"]["code"] == "SOURCE_TOO_LARGE"


def test_submission_requires_json(client):
    response = client.post("/api/v1/analyses", data="not-json", content_type="text/plain")
    assert response.status_code == 400
    assert assert_request_id(response)["error"]["code"] == "JSON_REQUIRED"


def test_analysis_routes_use_gateway_contract(client):
    accepted = client.post("/api/v1/analyses", json={"filename": "tiny.py", "source": "pass"}).get_json()
    analysis_id = accepted["analysis_id"]

    listed = client.get("/api/v1/analyses?limit=5&offset=2")
    assert listed.status_code == 200
    assert_request_id(listed)
    assert listed.get_json()["limit"] == 5
    assert listed.get_json()["offset"] == 2

    detail = client.get(f"/api/v1/analyses/{analysis_id}")
    assert detail.status_code == 200
    assert_request_id(detail)
    assert detail.get_json()["status"] == "queued"

    results = client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert results.status_code == 202
    result_payload = assert_request_id(results)
    assert result_payload["status"] == "queued"

    deleted = client.delete(f"/api/v1/analyses/{analysis_id}")
    assert deleted.status_code == 200
    assert assert_request_id(deleted)["deleted"] is True


def test_invalid_analysis_ids_are_rejected_before_gateway(client):
    for url in (
        "/api/v1/analyses/not-a-uuid",
        "/api/v1/analyses/not-a-uuid/results",
    ):
        response = client.get(url)
        assert response.status_code == 404
        assert assert_request_id(response)["error"]["code"] == "HTTP_404"


def test_pagination_errors_are_stable(client):
    response = client.get("/api/v1/analyses?limit=abc")
    assert response.status_code == 400
    assert assert_request_id(response)["error"]["code"] == "INVALID_PAGINATION"

    response = client.get("/api/v1/analyses?limit=101")
    assert response.status_code == 400
    assert assert_request_id(response)["error"]["code"] == "INVALID_PAGINATION"


def test_missing_analysis_gateway_is_honestly_unavailable():
    client = create_app({"TESTING": True}).test_client()
    response = client.post("/api/v1/analyses", json={"filename": "x.py", "source": "pass"})
    assert response.status_code == 503
    payload = assert_request_id(response)
    assert payload["error"]["code"] == "ANALYSIS_SERVICE_UNAVAILABLE"
    assert payload["reason"] == "ANALYSIS_SERVICE_UNAVAILABLE"


def test_missing_model_is_not_reported_as_ready():
    client = create_app({"TESTING": True}).test_client()
    response = client.get("/api/v1/model")
    assert response.status_code == 503
    assert assert_request_id(response)["available"] is False
    assert response.get_json()["reason"] == "model_service_not_configured"


def test_unavailable_model_status_always_includes_a_reason():
    client = create_app({"TESTING": True, "MODEL_STATUS_PROVIDER": lambda: {"available": False}}).test_client()
    response = client.get("/api/v1/model")
    assert response.status_code == 503
    payload = assert_request_id(response)
    assert payload == {
        "available": False,
        "reason": "model_unavailable",
        "request_id": response.headers["X-Request-ID"],
    }


def test_injected_model_status_is_returned_without_loading_artifact():
    client = create_app(
        {
            "TESTING": True,
            "MODEL_STATUS_PROVIDER": lambda: {
                "available": True,
                "model_name": "logistic_regression",
                "model_version": "0.1.0",
                "selected_threshold": 0.4165138982027574,
            },
        }
    ).test_client()
    response = client.get("/api/v1/model")
    assert response.status_code == 200
    payload = assert_request_id(response)
    assert payload["model_name"] == "logistic_regression"


def test_evaluation_matches_reported_values_and_keeps_all_review_reservations(client):
    response = client.get("/api/v1/evaluation")
    assert response.status_code == 200
    payload = assert_request_id(response)

    assert payload["status"] == "provisional_review_required"
    assert payload["dataset"] == {"name": "Defectors v2", "doi": "10.5281/zenodo.7708984"}
    assert payload["model"] == {"name": "logistic_regression", "version": "0.1.0"}
    assert payload["threshold"] == {
        "value": 0.4165138982027574,
        "selected_on": "validation",
        "test_used_for_selection": False,
    }
    assert payload["metrics"] == {
        "precision": 0.1296529175050302,
        "recall": 0.8274478330658106,
        "f1": 0.2241791693846488,
        "pr_auc_average_precision": 0.14480605091567358,
        "roc_auc": 0.5390064279172111,
    }
    assert payload["confusion_matrix"] == {"labels": [0, 1], "values": [[1789, 6921], [215, 1031]]}
    assert payload["test_distribution"] == {
        "raw_rows": 10000,
        "usable_rows": 9956,
        "dropped_null_content": 44,
        "negative": 8710,
        "positive": 1246,
        "positive_rate": 0.12515066291683408,
    }
    assert payload["review_conflict"] == {
        "bug25": "HOLD_REVIEW_REQUIRED",
        "bug26": "approval reported; reconcile with BUG-25",
        "reported_overlap_exact_contents": 98,
        "reported_overlap_repo_filepath_pairs": 5379,
    }
    assert "not a calibrated probability" in payload["interpretation"]
    assert "unseen repositories" in payload["interpretation"]
