from __future__ import annotations

import hashlib
import json
import sys
import types
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from src import bug_predictor_inference as inference


def make_zip(entries, compression=zipfile.ZIP_STORED):
    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return output.getvalue()


def test_model_load_requires_independent_trusted_checksum_before_joblib(tmp_path, monkeypatch):
    artifact = tmp_path / "model.joblib"
    manifest_path = tmp_path / "model_manifest.json"
    artifact.write_bytes(b"untrusted pickle bytes")
    manifest_path.write_text(json.dumps({"artifact_sha256": "0" * 64}), encoding="utf-8")
    monkeypatch.setattr(inference, "MODEL_PATH", artifact)
    monkeypatch.setattr(inference, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(inference, "TRUSTED_MODEL_SHA256", "1" * 64)
    fake_joblib = types.SimpleNamespace(load=lambda _path: pytest.fail("joblib.load must not run"))
    monkeypatch.setitem(sys.modules, "joblib", fake_joblib)

    with pytest.raises(RuntimeError, match="ancre de confiance"):
        inference._load_contract()


def test_model_load_checks_manifest_consistency_before_deserialization(tmp_path, monkeypatch):
    artifact = tmp_path / "model.joblib"
    manifest_path = tmp_path / "model_manifest.json"
    artifact.write_bytes(b"approved model bytes")
    actual = hashlib.sha256(artifact.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps({"artifact_sha256": "0" * 64}), encoding="utf-8")
    monkeypatch.setattr(inference, "MODEL_PATH", artifact)
    monkeypatch.setattr(inference, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(inference, "TRUSTED_MODEL_SHA256", actual)
    fake_joblib = types.SimpleNamespace(load=lambda _path: pytest.fail("joblib.load must not run"))
    monkeypatch.setitem(sys.modules, "joblib", fake_joblib)

    with pytest.raises(RuntimeError, match="manifeste"):
        inference._load_contract()


def test_model_load_deserializes_only_after_both_checks(tmp_path, monkeypatch):
    artifact = tmp_path / "model.joblib"
    manifest_path = tmp_path / "model_manifest.json"
    artifact.write_bytes(b"approved model bytes")
    actual = hashlib.sha256(artifact.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps({"artifact_sha256": actual}), encoding="utf-8")
    monkeypatch.setattr(inference, "MODEL_PATH", artifact)
    monkeypatch.setattr(inference, "MANIFEST_PATH", manifest_path)
    monkeypatch.setattr(inference, "TRUSTED_MODEL_SHA256", actual)
    model = types.SimpleNamespace(predict_proba=lambda _inputs: [[0.2, 0.8]])
    def load_verified_stream(stream):
        assert stream.read() == b"approved model bytes"
        return model

    fake_joblib = types.SimpleNamespace(load=load_verified_stream)
    monkeypatch.setitem(sys.modules, "joblib", fake_joblib)

    loaded, manifest = inference._load_contract()

    assert loaded is model
    assert manifest["artifact_sha256"] == actual


def test_score_has_no_unapproved_production_threshold_or_class(monkeypatch):
    model = types.SimpleNamespace(predict_proba=lambda _inputs: [[0.2, 0.8]])
    monkeypatch.setattr(
        inference,
        "_load_contract",
        lambda: (model, {"selected_threshold": 0.4165, "score_semantics": "exploratory score"}),
    )

    result = inference.score_python_source("print('hello')", file_id="sample.py")

    assert result["risk_score"] == pytest.approx(0.8)
    assert "threshold" not in result
    assert "risk_class" not in result
    assert "probabilité" in result["warning"]


def test_zip_rejects_traversal_and_symlink():
    traversal = make_zip([("../escape.py", b"print('x')")])
    with pytest.raises(ValueError, match="chemin dangereux"):
        inference.score_zip_bytes(traversal)

    symlink_info = zipfile.ZipInfo("link.py")
    symlink_info.create_system = 3
    symlink_info.external_attr = (0o120777 << 16)
    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(symlink_info, "target.py")
    with pytest.raises(ValueError, match="lien symbolique"):
        inference.score_zip_bytes(output.getvalue())


def test_zip_enforces_cumulative_uncompressed_limit(monkeypatch):
    monkeypatch.setattr(inference, "MAX_TOTAL_UNCOMPRESSED_BYTES", 10)
    payload = make_zip([("a.py", b"12345678"), ("b.py", b"abcdefgh")])

    with pytest.raises(ValueError, match="total décompressé"):
        inference.score_zip_bytes(payload)


def test_github_redirect_is_validated_before_second_request(monkeypatch):
    calls = []
    monkeypatch.setattr(
        inference,
        "_fetch_pinned_github_url",
        lambda url: calls.append(url) or (302, {"Location": "https://attacker.example/payload.zip"}, b""),
    )

    with pytest.raises(ValueError, match="URL HTTPS publiques GitHub"):
        inference.score_github_snapshot_zip("https://github.com/acme/project/archive/main.zip")

    assert len(calls) == 1
    assert calls == ["https://github.com/acme/project/archive/main.zip"]


def test_github_connection_uses_validated_ip_and_hostname_for_tls(monkeypatch):
    targets = []
    names = []

    class FakeContext:
        def wrap_socket(self, sock, *, server_hostname):
            names.append(server_hostname)
            return sock

    def fake_create_connection(address, timeout):
        targets.append(address)
        return object()

    monkeypatch.setattr(inference.socket, "create_connection", fake_create_connection)
    connection = inference._PinnedHTTPSConnection("github.com", "8.8.8.8")
    connection._context = FakeContext()
    connection.connect()

    assert targets == [("8.8.8.8", 443)]
    assert names == ["github.com"]


def test_zip_loads_model_once_for_all_python_members(monkeypatch):
    loads = []
    model = types.SimpleNamespace(predict_proba=lambda sources: [[0.2, 0.8] for _ in sources])
    monkeypatch.setattr(inference, "_load_contract", lambda: loads.append(True) or (model, {}))
    archive = make_zip([("a.py", b"print('a')"), ("b.py", b"print('b')")])

    results = inference.score_zip_bytes(archive)

    assert len(results) == 2
    assert len(loads) == 1


def test_local_python_file_is_bounded_before_model_load(tmp_path, monkeypatch):
    source = tmp_path / "large.py"
    source.write_bytes(b"x" * (inference.MAX_SOURCE_BYTES + 1))
    monkeypatch.setattr(inference, "_load_contract", lambda: pytest.fail("invalid input must be rejected first"))

    with pytest.raises(ValueError, match="trop volumineux"):
        inference.score_python_file(source)


def test_notebook_keeps_test_split_unopened_and_data_root_configurable():
    notebook_path = (
        Path(__file__).parents[2]
        / "notebooks"
        / "colab-sprint-3"
        / "10_experimenter_robustesse_modele.ipynb"
    )
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    source = "\n".join("".join(cell.get("source", [])) for cell in notebook["cells"])

    assert "BUGPREDICTOR_DATA_ROOT" in source
    assert "REVIEW_APPROVED = False" in source
    assert "test_prepared.parquet" not in source
    assert "joblib.dump" not in source
    assert "Aucun seuil de production n’est choisi ni publié ici" in source
    assert "BUGPREDICTOR_MODEL_SHA256" in source
    assert "joblib.load(io.BytesIO(model_bytes))" in source
    assert "joblib.load(MODEL_PATH)" not in source
    assert "if not review_ready" in source


def test_model_manifest_has_no_local_path_or_active_threshold():
    repo_root = Path(__file__).parents[2]
    manifest = json.loads((repo_root / "backend/models/model_manifest.json").read_text(encoding="utf-8"))

    assert manifest["ticket"] == "BUG-27"
    assert manifest["artifact_status"] == "reference_only_not_approved_for_production"
    assert "selected_threshold" not in manifest
    assert "artifact_path" not in manifest
    assert "source_artifact" not in manifest
    assert not list(repo_root.rglob("*.joblib"))


def test_zip_total_limit_includes_non_python_members(monkeypatch):
    monkeypatch.setattr(inference, "MAX_TOTAL_UNCOMPRESSED_BYTES", 10)
    payload = make_zip([("README.txt", b"12345678"), ("notes.bin", b"abcdefgh")])

    with pytest.raises(ValueError, match="total décompressé"):
        inference.score_zip_bytes(payload)
