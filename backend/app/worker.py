from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path
from threading import Event

from app.ml_service import ModelService, ModelUnavailable
from app.persistence import (
    claim_next_analysis,
    cleanup_expired_analyses,
    fail_analysis,
    finish_analysis,
    get_analysis,
    initialize_database,
    recover_stale_analyses,
    update_progress,
)

LOG = logging.getLogger("bugpredictor.worker")


class AnalysisWorker:
    def __init__(self, database_path: str | Path, jobs_dir: str | Path, model_service: ModelService):
        self.database_path = Path(database_path)
        self.jobs_dir = Path(jobs_dir)
        self.model_service = model_service
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def run_once(self) -> bool:
        analysis_id = claim_next_analysis(self.database_path)
        if not analysis_id:
            return False
        work_dir = self.jobs_dir / analysis_id
        try:
            row = get_analysis(self.database_path, analysis_id)
            if row is None:
                return True
            paths = sorted(path for path in work_dir.rglob("*.py") if path.is_file())
            if not paths:
                raise ValueError("Aucune source temporaire disponible pour l’analyse.")
            results: list[dict] = []
            for start in range(0, len(paths), 50):
                group = paths[start : start + 50]
                batch = []
                for path in group:
                    relative = path.relative_to(work_dir).as_posix()
                    batch.append((relative, path.read_text(encoding="utf-8")))
                results.extend(self.model_service.score_many(batch))
                update_progress(self.database_path, analysis_id, min(start + len(group), len(paths)))
            results.sort(key=lambda result: result["risk_score"], reverse=True)
            finish_analysis(self.database_path, analysis_id, results)
        except ModelUnavailable:
            LOG.exception("Model unavailable while processing analysis %s", analysis_id)
            fail_analysis(
                self.database_path,
                analysis_id,
                "MODEL_UNAVAILABLE",
                "Le modèle est indisponible ou ne correspond pas au manifeste.",
            )
        except Exception:
            LOG.exception("Analysis failed: %s", analysis_id)
            fail_analysis(
                self.database_path,
                analysis_id,
                "ANALYSIS_FAILED",
                "L’analyse n’a pas pu être terminée. Réessayez ou vérifiez les fichiers importés.",
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        return True

    def run_forever(self, stop: Event | None = None, poll_seconds: float = 0.5) -> None:
        stop = stop or Event()
        last_housekeeping = 0.0
        while not stop.is_set():
            now = time.monotonic()
            if now - last_housekeeping >= 60:
                recover_stale_analyses(self.database_path)
                cleanup_expired_analyses(self.database_path, self.jobs_dir)
                last_housekeeping = now
            if not self.run_once():
                stop.wait(poll_seconds)


def main() -> None:
    from app.config import Config

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    config = Config()
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.JOBS_DIR.mkdir(parents=True, exist_ok=True)
    initialize_database(config.DATABASE_PATH)
    service = ModelService(config.MODEL_PATH, config.MANIFEST_PATH)
    AnalysisWorker(config.DATABASE_PATH, config.JOBS_DIR, service).run_forever()


if __name__ == "__main__":
    main()
