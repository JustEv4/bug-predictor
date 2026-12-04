from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from app.errors import APIError
from app.persistence import (
    create_analysis,
    delete_analysis,
    get_analysis,
    initialize_database,
    list_analyses,
)


class SqliteAnalysisGateway:
    """Persist analysis metadata behind the API gateway boundary.

    Source contents are deliberately not written by this adapter. A later worker
    integration can accept validated source files through an explicit job store.
    """

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        initialize_database(self.database_path)

    def submit(self, payload: dict[str, Any]) -> dict[str, Any]:
        analysis_id = str(uuid.uuid4())
        input_type = "github_snapshot" if "github_url" in payload else "source"
        file_count = 1
        create_analysis(self.database_path, analysis_id, input_type, file_count)
        return {
            "analysis_id": analysis_id,
            "status": "queued",
            "file_count": file_count,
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
        results = json.loads(row.get("results_json") or "[]")
        return {"analysis_id": analysis_id, "status": row["status"], "results": results}

    def delete(self, analysis_id: str) -> dict[str, Any]:
        row = get_analysis(self.database_path, analysis_id)
        if row is None:
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        if row["status"] == "processing":
            raise APIError("ANALYSIS_RUNNING", "Une analyse en cours ne peut pas être supprimée.", 409)
        if not delete_analysis(self.database_path, analysis_id):
            raise APIError("ANALYSIS_NOT_FOUND", "Analyse introuvable.", 404)
        return {"deleted": True}

    @staticmethod
    def _serialize(row: dict[str, Any], *, include_results: bool = False) -> dict[str, Any]:
        result = {
            "id": row["id"],
            "status": row["status"],
            "input_type": row["input_type"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "finished_at": row["finished_at"],
            "file_count": row["file_count"],
            "processed_count": row["processed_count"],
            "error_code": row["error_code"],
            "error_message": row["error_message"],
        }
        if include_results:
            result["results"] = json.loads(row.get("results_json") or "[]")
        return result
