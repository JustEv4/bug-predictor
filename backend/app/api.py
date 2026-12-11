from __future__ import annotations

import re
from pathlib import PureWindowsPath
from urllib.parse import urlsplit

from flask import Blueprint, current_app, jsonify, request

from app.errors import APIError
from app.evaluation import EVALUATION
from app.validation import InputError, parse_zip_archive

api = Blueprint("api", __name__)


def _analysis_gateway():
    gateway = current_app.extensions.get("analysis_gateway")
    if gateway is None:
        raise APIError(
            "ANALYSIS_SERVICE_UNAVAILABLE",
            "Le service d’analyse n’est pas encore configuré.",
            503,
        )
    return gateway


def _json_object() -> dict:
    if not request.is_json:
        raise APIError("JSON_REQUIRED", "Le corps doit être un objet JSON.", 400)
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise APIError("INVALID_JSON_BODY", "Le corps doit être un objet JSON valide.", 400)
    return payload


def _validate_github_url(value: str) -> None:
    if any(char.isspace() or ord(char) < 33 or ord(char) > 126 for char in value) or any(
        char in value for char in "%?#\\"
    ):
        raise APIError("INVALID_GITHUB_URL", "github_url contient des caractères interdits.", 400)
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise APIError("INVALID_GITHUB_URL", "github_url n’est pas une URL GitHub valide.", 400) from exc

    path = parsed.path[1:] if parsed.path.startswith("/") else parsed.path
    if path.endswith("/"):
        path = path[:-1]
    path_parts = path.split("/")
    valid_repo_path = (
        len(path_parts) == 2
        and bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", path_parts[0]))
        and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", path_parts[1].removesuffix(".git")))
    )
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname is None
        or parsed.hostname.lower() not in {"github.com", "www.github.com"}
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
        or not valid_repo_path
    ):
        raise APIError(
            "INVALID_GITHUB_URL",
            "Utilisez une URL HTTPS de dépôt GitHub au format https://github.com/{owner}/{repo}.",
            400,
        )


def _validate_submission(payload: dict) -> None:
    source_present = "source" in payload
    github_present = "github_url" in payload
    if source_present == github_present:
        raise APIError(
            "INVALID_ANALYSIS_REQUEST",
            "Fournissez soit source avec filename, soit github_url.",
            400,
        )
    if source_present:
        source = payload.get("source")
        filename = payload.get("filename")
        if not isinstance(source, str) or not isinstance(filename, str):
            raise APIError("INVALID_ANALYSIS_REQUEST", "source et filename doivent être des chaînes.", 400)
        if not source.strip():
            raise APIError("EMPTY_SOURCE", "Le code source ne peut pas être vide.", 400)
        try:
            source_bytes = source.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise APIError("INVALID_ENCODING", "Le code source doit être encodable en UTF-8.", 400) from exc
        if len(source_bytes) > current_app.config["MAX_SOURCE_BYTES"]:
            raise APIError("SOURCE_TOO_LARGE", "Le code source dépasse la taille maximale autorisée.", 413)

        windows_path = PureWindowsPath(filename)
        path_parts = filename.split("/")
        if (
            not filename.strip()
            or len(filename) > 240
            or not filename.isprintable()
            or "\\" in filename
            or "\x00" in filename
            or ":" in filename
            or not filename.endswith(".py")
            or filename.startswith("/")
            or windows_path.is_absolute()
            or windows_path.drive
            or any(part in {"", ".", ".."} for part in path_parts)
        ):
            raise APIError(
                "INVALID_FILENAME",
                "filename doit être un chemin Python relatif sûr de 240 caractères maximum.",
                400,
            )
    else:
        github_url = payload.get("github_url")
        if not isinstance(github_url, str) or len(github_url) > 2048:
            raise APIError("INVALID_GITHUB_URL", "github_url doit être une URL GitHub valide.", 400)
        _validate_github_url(github_url)


def _zip_submission() -> dict:
    """Validate one multipart ZIP upload and return inert Python source text."""
    if request.form or set(request.files.keys()) != {"archive"}:
        raise APIError("INVALID_ARCHIVE_UPLOAD", "Fournissez uniquement une archive ZIP dans le champ archive.", 400)
    uploads = request.files.getlist("archive")
    if len(uploads) != 1:
        raise APIError("INVALID_ARCHIVE_UPLOAD", "Fournissez exactement une archive ZIP.", 400)
    upload = uploads[0]
    if not upload.filename or not upload.filename.lower().endswith(".zip"):
        raise APIError("INVALID_ARCHIVE_UPLOAD", "Le fichier téléversé doit porter l’extension .zip.", 400)

    max_archive_bytes = current_app.config["MAX_ARCHIVE_BYTES"]
    raw = upload.stream.read(max_archive_bytes + 1)
    if len(raw) > max_archive_bytes:
        raise APIError("ARCHIVE_TOO_LARGE", "L’archive dépasse la limite de 50 Mo.", 413)
    try:
        sources = parse_zip_archive(raw)
    except InputError as exc:
        raise APIError(exc.code, str(exc), exc.status) from exc
    return {
        "input_type": "zip",
        "sources": [{"path": source.path, "content": source.content} for source in sources],
    }


@api.get("/health")
def health():
    return jsonify({"status": "ok", "service": "bugpredictor-api"})


@api.get("/api/v1/model")
def model_status():
    provider = current_app.extensions.get("model_status_provider")
    if provider is None:
        return jsonify({"available": False, "reason": "model_service_not_configured"}), 503
    status = provider() if callable(provider) else provider.status()
    if not isinstance(status, dict) or not status.get("available"):
        reason = status.get("reason") if isinstance(status, dict) else None
        return jsonify({"available": False, "reason": str(reason or "model_unavailable")}), 503
    return jsonify(status), 200


@api.get("/api/v1/evaluation")
def evaluation():
    return jsonify(EVALUATION)


@api.post("/api/v1/analyses")
def submit_analysis():
    if request.mimetype == "multipart/form-data":
        payload = _zip_submission()
    else:
        payload = _json_object()
        _validate_submission(payload)
    accepted = _analysis_gateway().submit(payload)
    return jsonify(accepted), 202


@api.get("/api/v1/analyses")
def list_analyses():
    try:
        limit = int(request.args.get("limit", "20"))
        offset = int(request.args.get("offset", "0"))
    except ValueError as exc:
        raise APIError("INVALID_PAGINATION", "limit et offset doivent être des entiers.", 400) from exc
    if not 1 <= limit <= 100 or offset < 0:
        raise APIError("INVALID_PAGINATION", "limit doit être entre 1 et 100 et offset positif.", 400)
    return jsonify(_analysis_gateway().list(limit=limit, offset=offset))


@api.get("/api/v1/analyses/<uuid:analysis_id>")
def analysis_detail(analysis_id):
    return jsonify(_analysis_gateway().get(str(analysis_id)))


@api.get("/api/v1/analyses/<uuid:analysis_id>/results")
def analysis_results(analysis_id):
    result = _analysis_gateway().results(str(analysis_id))
    body, status = result if isinstance(result, tuple) else (result, 200)
    return jsonify(body), status


@api.delete("/api/v1/analyses/<uuid:analysis_id>")
def delete_analysis(analysis_id):
    return jsonify(_analysis_gateway().delete(str(analysis_id)))
