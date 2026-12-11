from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from app.errors import APIError
from app.persistence import (
    connect,
    delete_analysis,
    get_analysis,
    initialize_database,
    list_analyses,
    reconcile_orphaned_job_directories,
    utc_now,
)
from app.validation import InputError, decode_python_source, import_github_repository, parse_python_uploads


class SqliteAnalysisGateway:
    """SQLite metadata adapter plus atomic inert storage of validated source text."""

    def __init__(self, database_path: str | Path, jobs_dir: str | Path):
        self.database_path = Path(database_path)
        self.jobs_dir = Path(jobs_dir)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        initialize_database(self.database_path)
        reconcile_orphaned_job_directories(self.database_path, self.jobs_dir)

    def submit(self, payload: dict[str, Any]) -> dict[str, Any]:
        if "github_url" in payload:
            try:
                sources = import_github_repository(payload["github_url"])
            except InputError as exc:
                raise APIError(exc.code, str(exc), exc.status) from exc
            input_type = "github"
        elif "sources" in payload:
            try:
                uploaded_sources = payload.get("sources")
                if not isinstance(uploaded_sources, list):
                    raise TypeError("sources must be a list")
                files = [
                    (item.get("path"), item.get("content").encode("utf-8"))
                    for item in uploaded_sources
                    if isinstance(item, dict) and isinstance(item.get("content"), str)
                ]
                if len(files) != len(uploaded_sources):
                    raise TypeError("each source must contain path and text content")
                sources = parse_python_uploads(files)
            except (AttributeError, TypeError, InputError) as exc:
                raise APIError(
                    "INVALID_ANALYSIS_REQUEST", "Le gateway attend des fichiers Python UTF-8 déjà validés.", 400
                ) from exc
            input_type = "zip"
        else:
            try:
                source = decode_python_source(payload.get("filename"), payload.get("source").encode("utf-8"))
            except (AttributeError, TypeError, InputError) as exc:
                raise APIError(
                    "INVALID_ANALYSIS_REQUEST", "Le gateway attend un fichier Python UTF-8 déjà validé.", 400
                ) from exc
            sources = [source]
            input_type = "source"
        analysis_id = str(uuid.uuid4())
        job_dir = self.jobs_dir / analysis_id
        temporary = self.jobs_dir / f".{analysis_id}.{uuid.uuid4().hex}.tmp"
        db = connect(self.database_path)
        try:
            # Keep the queued row invisible until the atomically renamed source is present.
            db.execute("BEGIN IMMEDIATE")
            temporary.mkdir(mode=0o700)
            file_path = temporary / "sources.json"
            with file_path.open("x", encoding="utf-8") as stream:
                json.dump(
                    {
                        "version": 1,
                        "files": [{"path": item.path, "content": item.content} for item in sources],
                    },
                    stream,
                    ensure_ascii=False,
                )
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(file_path, 0o600)
            os.replace(temporary, job_dir)
            now = utc_now()
            db.execute(
                "INSERT INTO analyses(id,status,input_type,created_at,updated_at,file_count) "
                "VALUES(?,?,?,?,?,?)",
                (analysis_id, "queued", input_type, now, now, len(sources)),
            )
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            shutil.rmtree(temporary, ignore_errors=True)
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        finally:
            db.close()
        return {
            "analysis_id": analysis_id,
            "status": "queued",
            "file_count": len(sources),
            "message": "Analyse acceptée et enregistrée dans la file.",
        }

    def list(self, *, limit: int, offset: int) -> dict[str, Any]:
        items, total = list_analyses(self.database_path, limit, offset)
        return {"items": [self._serialize(item) for item in items], "total": total, "limit": limit, "offset": offset}

    def get(self, analysis_id: str) -> dict[str, Any]:
        row = get_analysis(self.database_path, analysis_id)
        if row is None:
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        return self._serialize(row, include_results=row["status"] == "succeeded")

    def results(self, analysis_id: str) -> tuple[dict[str, Any], int] | dict[str, Any]:
        row = get_analysis(self.database_path, analysis_id)
        if row is None:
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        if row["status"] in {"queued", "processing"}:
            return {"analysis_id": analysis_id, "status": row["status"], "results": []}, 202
        if row["status"] == "failed":
            raise APIError(row["error_code"] or "ANALYSIS_FAILED", row["error_message"] or "Analyse échouée.", 409)
        return {
            "analysis_id": analysis_id,
            "status": row["status"],
            "results": json.loads(row.get("results_json") or "[]"),
        }

    def delete(self, analysis_id: str) -> dict[str, Any]:
        row = get_analysis(self.database_path, analysis_id)
        if row is None:
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        if row["status"] == "processing":
            raise APIError("ANALYSIS_RUNNING", "Une analyse en cours ne peut pas être supprimée.", 409)
        if not delete_analysis(self.database_path, analysis_id):
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        shutil.rmtree(self.jobs_dir / analysis_id, ignore_errors=True)
        return {"deleted": True}

    @staticmethod
    def _serialize(row: dict[str, Any], *, include_results: bool = False) -> dict[str, Any]:
        result = {
            key: row[key]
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
        if include_results:
            result["results"] = json.loads(row.get("results_json") or "[]")
        return result
