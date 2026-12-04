from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path, PurePosixPath

from flask import Blueprint, current_app, jsonify, request

from app.evaluation import EVALUATION
from app.ml_service import ModelService
from app.persistence import (
    create_analysis,
    delete_analysis,
    get_analysis,
    get_setting,
    list_analyses,
    set_setting,
)
from app.validation import InputError, parse_request_sources

api = Blueprint("api", __name__)


def _db_path() -> Path:
    return Path(current_app.config["DATABASE_PATH"])


def _serialize(row: dict, include_results: bool = False) -> dict:
    value = {
        key: row.get(key)
        for key in (
            "id",
            "status",
            "input_type",
            "created_at",
            "updated_at",
            "finished_at",
            "file_count",
            "processed_count",
            "error_code",
            "error_message",
        )
    }
    if include_results and row.get("results_json"):
        value["results"] = json.loads(row["results_json"])
    return value


def _write_sources(job_dir: Path, sources) -> None:
    root = job_dir.resolve()
    for source in sources:
        relative = PurePosixPath(source.path)
        if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
            raise InputError("UNSAFE_SOURCE_PATH", "Le chemin relatif d’un fichier est invalide.")
        target = (root.joinpath(*relative.parts)).resolve()
        if root not in target.parents:
            raise InputError("UNSAFE_SOURCE_PATH", "Le fichier sort du dossier temporaire.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.content, encoding="utf-8", newline="")


@api.get("/health")
def health():
    return jsonify({"status": "ok", "service": "bugpredictor-api"})


@api.get("/api/v1/model")
def model_status():
    config = current_app.config
    status = ModelService(config["MODEL_PATH"], config["MANIFEST_PATH"]).status()
    return jsonify(status), (200 if status.get("available") else 503)


@api.get("/api/v1/evaluation")
def evaluation():
    return jsonify(EVALUATION)


@api.post("/api/v1/analyses")
def submit_analysis():
    try:
        input_type, sources = parse_request_sources(request, current_app.config)
        if not sources:
            raise InputError("NO_PYTHON_FILES", "Aucun fichier Python admissible n’a été reçu.")
        analysis_id = str(uuid.uuid4())
        jobs_dir = Path(current_app.config["JOBS_DIR"])
        jobs_dir.mkdir(parents=True, exist_ok=True)
        job_dir = jobs_dir / analysis_id
        job_dir.mkdir(mode=0o700)
        try:
            _write_sources(job_dir, sources)
            create_analysis(_db_path(), analysis_id, input_type, len(sources))
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        return jsonify(
            {
                "analysis_id": analysis_id,
                "status": "queued",
                "file_count": len(sources),
                "message": "Analyse ajoutée à la file. Le code est traité comme du texte et n’est jamais exécuté.",
            }
        ), 202
    except InputError as exc:
        return jsonify({"error": {"code": exc.code, "message": str(exc)}}), exc.status


@api.get("/api/v1/analyses")
def analyses_list():
    try:
        limit = min(max(int(request.args.get("limit", 20)), 1), 100)
        offset = max(int(request.args.get("offset", 0)), 0)
    except ValueError:
        return jsonify({"error": {"code": "INVALID_PAGINATION", "message": "limit/offset invalides."}}), 400
    rows, total = list_analyses(_db_path(), limit, offset)
    items = [_serialize(row) for row in rows]
    return jsonify({"items": items, "total": total, "limit": limit, "offset": offset})


@api.get("/api/v1/analyses/<analysis_id>")
def analysis_detail(analysis_id: str):
    row = get_analysis(_db_path(), analysis_id)
    if row is None:
        return jsonify({"error": {"code": "ANALYSIS_NOT_FOUND", "message": "Analyse introuvable."}}), 404
    return jsonify(_serialize(row, include_results=row["status"] == "succeeded"))


@api.get("/api/v1/analyses/<analysis_id>/results")
def analysis_results(analysis_id: str):
    row = get_analysis(_db_path(), analysis_id)
    if row is None:
        return jsonify({"error": {"code": "ANALYSIS_NOT_FOUND", "message": "Analyse introuvable."}}), 404
    if row["status"] in ("queued", "processing"):
        return jsonify({"analysis_id": analysis_id, "status": row["status"], "results": []}), 202
    if row["status"] == "failed":
        return jsonify({"error": {"code": row["error_code"], "message": row["error_message"]}}), 409
    return jsonify(
        {"analysis_id": analysis_id, "status": row["status"], "results": json.loads(row["results_json"] or "[]")}
    )


@api.delete("/api/v1/analyses/<analysis_id>")
def remove_analysis(analysis_id: str):
    row = get_analysis(_db_path(), analysis_id)
    if row is None:
        return jsonify({"error": {"code": "ANALYSIS_NOT_FOUND", "message": "Analyse introuvable."}}), 404
    if row["status"] == "processing":
        return jsonify(
            {"error": {"code": "ANALYSIS_RUNNING", "message": "Une analyse en cours ne peut pas être supprimée."}}
        ), 409
    deleted = delete_analysis(_db_path(), analysis_id)
    shutil.rmtree(Path(current_app.config["JOBS_DIR"]) / analysis_id, ignore_errors=True)
    return (
        (jsonify({"deleted": True}), 200)
        if deleted
        else (jsonify({"error": {"code": "ANALYSIS_RUNNING", "message": "L’analyse est en cours."}}), 409)
    )


@api.get("/api/v1/settings")
def get_settings():
    retention = int(get_setting(_db_path(), "history_retention_days", "30"))
    config = current_app.config
    return jsonify(
        {
            "history_retention_days": retention,
            "limits": {
                "source_bytes": config["MAX_SOURCE_BYTES"],
                "archive_bytes": config["MAX_ARCHIVE_BYTES"],
                "python_files": config["MAX_PY_FILES"],
                "zip_entries": config.get("MAX_ZIP_ENTRIES", 5_000),
                "expanded_bytes": config["MAX_TOTAL_UNCOMPRESSED_BYTES"],
            },
        }
    )


@api.patch("/api/v1/settings")
def update_settings():
    payload = request.get_json(silent=True)
    days = payload.get("history_retention_days") if isinstance(payload, dict) else None
    if not isinstance(days, int) or not 1 <= days <= 365:
        return jsonify(
            {
                "error": {
                    "code": "INVALID_SETTING",
                    "message": "history_retention_days doit être un entier entre 1 et 365.",
                }
            }
        ), 400
    set_setting(_db_path(), "history_retention_days", str(days))
    return jsonify({"history_retention_days": days})


def register_error_handlers(app) -> None:
    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify(
            {"error": {"code": "REQUEST_TOO_LARGE", "message": "La requête dépasse la limite autorisée."}}
        ), 413

    @app.errorhandler(500)
    def internal_error(_error):
        return jsonify({"error": {"code": "INTERNAL_ERROR", "message": "Une erreur inattendue est survenue."}}), 500
