"""Separate SQLite analysis worker; it never executes submitted Python code."""

from __future__ import annotations

import json
import logging
import math
import os
import time
from pathlib import Path
from typing import Callable

from app.persistence import (
    claim_next_analysis,
    fail_analysis,
    finish_analysis,
    heartbeat_analysis,
    initialize_database,
    update_progress,
)
from app.validation import InputError, parse_python_uploads
from src import bug_predictor_inference as inference

LOGGER = logging.getLogger(__name__)
DEFAULT_LEASE_SECONDS = 600
MAX_SOURCE_BUNDLE_BYTES = 100_000_000


class WorkerError(Exception):
    """Safe worker error with stable public code/message."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.public_message = message


def _read_sources(job_dir: Path) -> list[tuple[str, str]]:
    """Load and revalidate the gateway's inert JSON source bundle."""
    source_file = job_dir / "sources.json"
    if job_dir.is_symlink() or source_file.is_symlink():
        raise WorkerError("INVALID_JOB_INPUT", "Le contenu de l’analyse ne peut pas être lu.")
    try:
        if source_file.stat().st_size > MAX_SOURCE_BUNDLE_BYTES:
            raise WorkerError("INVALID_JOB_INPUT", "Le contenu de l’analyse dépasse la limite autorisée.")
        payload = json.loads(source_file.read_text(encoding="utf-8"))
    except WorkerError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise WorkerError("INVALID_JOB_INPUT", "Le contenu de l’analyse ne peut pas être lu.") from exc
    if not isinstance(payload, dict) or payload.get("version") != 1 or not isinstance(payload.get("files"), list):
        raise WorkerError("INVALID_JOB_INPUT", "Le contenu de l’analyse n’a pas le format attendu.")
    try:
        sources = parse_python_uploads(
            [(item["path"], item["content"].encode("utf-8")) for item in payload["files"]]
        )
    except (InputError, KeyError, AttributeError, TypeError) as exc:
        raise WorkerError("INVALID_JOB_INPUT", "Le contenu de l’analyse n’est pas valide.") from exc
    return [(source.path, source.content) for source in sources]


def process_one(
    database_path: str | Path,
    jobs_dir: str | Path,
    *,
    scorer: Callable[[str, str], dict] | None = None,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> str | None:
    """Claim and process at most one job. Returns its id, or None when the queue is empty."""
    database_path = Path(database_path)
    jobs_dir = Path(jobs_dir)
    claim = claim_next_analysis(database_path, lease_seconds=lease_seconds)
    if claim is None:
        return None
    analysis_id, lease_token = claim
    job_dir = jobs_dir / analysis_id

    def heartbeat(processed: int) -> None:
        if not heartbeat_analysis(database_path, analysis_id, lease_token, lease_seconds=lease_seconds):
            raise WorkerError("LEASE_LOST", "Le traitement a été interrompu car son bail a expiré.")
        if processed and not update_progress(database_path, analysis_id, processed, lease_token):
            raise WorkerError("LEASE_LOST", "Le traitement a été interrompu car son bail a expiré.")

    try:
        sources = _read_sources(job_dir)
        if scorer is None:
            try:
                model, manifest = inference._load_contract()
            except Exception as exc:
                raise WorkerError(
                    "MODEL_UNAVAILABLE", "Le modèle approuvé est indisponible; aucun résultat n’a été produit."
                ) from exc
            def score(path: str, source: str) -> dict:
                normalized = inference.normalize_python_source(source, path)
                return inference._score_normalized_source(model, manifest, normalized, path)
        else:
            score = scorer

        results = []
        for processed, (path, source) in enumerate(sources, start=1):
            heartbeat(processed - 1)
            try:
                result = score(path, source)
            except WorkerError:
                raise
            except Exception as exc:
                raise WorkerError("SCORING_FAILED", "Le calcul du score a échoué.") from exc
            risk_score = result.get("risk_score") if isinstance(result, dict) else None
            if (
                not isinstance(result, dict)
                or result.get("file_id") != path
                or isinstance(risk_score, bool)
                or not isinstance(risk_score, (int, float))
                or not math.isfinite(risk_score)
                or not 0 <= risk_score <= 1
            ):
                raise WorkerError("SCORING_FAILED", "Le moteur n’a pas fourni un résultat valide.")
            results.append(result)
            heartbeat(processed)
        if not finish_analysis(database_path, analysis_id, results, lease_token):
            LOGGER.warning("Worker lost lease before completion for analysis %s", analysis_id)
    except WorkerError as exc:
        fail_analysis(database_path, analysis_id, exc.code, exc.public_message, lease_token)
        if exc.code == "LEASE_LOST":
            LOGGER.info("Worker stopped after lease loss for analysis %s", analysis_id)
        else:
            LOGGER.warning("Analysis %s failed (%s)", analysis_id, exc.code)
    except Exception:
        fail_analysis(
            database_path,
            analysis_id,
            "WORKER_ERROR",
            "Une erreur interne a empêché le traitement de l’analyse.",
            lease_token,
        )
        LOGGER.exception("Unexpected worker error for analysis %s", analysis_id)
    return analysis_id


def run_worker(
    database_path: str | Path,
    jobs_dir: str | Path,
    *,
    poll_seconds: float = 1.0,
    stop_requested: Callable[[], bool] | None = None,
) -> None:
    """Poll continuously until stop_requested returns true (or forever by default)."""
    if poll_seconds <= 0:
        raise ValueError("poll_seconds must be positive")
    stop_requested = stop_requested or (lambda: False)
    initialize_database(database_path)
    while not stop_requested():
        if process_one(database_path, jobs_dir) is None:
            time.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(level=os.environ.get("BUGPREDICTOR_LOG_LEVEL", "INFO"))
    database = Path(os.environ.get("BUGPREDICTOR_DATABASE", "instance/bugpredictor.sqlite3"))
    jobs = Path(os.environ.get("BUGPREDICTOR_JOBS_DIR", "instance/jobs"))
    poll_seconds = float(os.environ.get("BUGPREDICTOR_WORKER_POLL_SECONDS", "1"))
    run_worker(database, jobs, poll_seconds=poll_seconds)


if __name__ == "__main__":
    main()
