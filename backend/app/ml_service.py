from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable

import joblib

from src.bug_predictor_inference import normalize_python_source


class ModelUnavailable(RuntimeError):
    pass


class ModelService:
    def __init__(self, model_path: str | Path, manifest_path: str | Path):
        self.model_path = Path(model_path)
        self.manifest_path = Path(manifest_path)
        self._model = None
        self._manifest: dict | None = None

    @property
    def manifest(self) -> dict:
        if self._manifest is None:
            self._load()
        return self._manifest or {}

    def _load(self) -> None:
        if self._model is not None:
            return
        if not self.model_path.is_file() or not self.manifest_path.is_file():
            raise ModelUnavailable("Artefact de modèle ou manifeste manquant.")
        try:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            expected = manifest["artifact_sha256"]
            actual = hashlib.sha256(self.model_path.read_bytes()).hexdigest()
            if actual != expected:
                raise ModelUnavailable("L’empreinte SHA-256 de l’artefact ne correspond pas au manifeste.")
            model = joblib.load(self.model_path)
            if not callable(getattr(model, "predict_proba", None)):
                raise ModelUnavailable("Le pipeline ne fournit pas predict_proba.")
        except ModelUnavailable:
            raise
        except Exception as exc:
            raise ModelUnavailable("Le pipeline ML ne peut pas être chargé.") from exc
        self._model = model
        self._manifest = manifest

    def status(self) -> dict:
        if not self.model_path.is_file() or not self.manifest_path.is_file():
            return {"available": False, "reason": "model_or_manifest_missing"}
        try:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            digest = hashlib.sha256(self.model_path.read_bytes()).hexdigest()
            if digest != manifest.get("artifact_sha256"):
                return {"available": False, "reason": "artifact_checksum_mismatch"}
            return {
                "available": True,
                "model_name": manifest.get("model_name"),
                "model_version": manifest.get("model_version"),
                "score_semantics": manifest.get("score_semantics"),
                "selected_threshold": manifest.get("selected_threshold"),
            }
        except Exception:
            return {"available": False, "reason": "manifest_invalid"}

    def score_many(self, sources: Iterable[tuple[str, str]]) -> list[dict]:
        batch = list(sources)
        if not batch:
            return []
        self._load()
        try:
            names = [name for name, _ in batch]
            content = [normalize_python_source(text, filename=name) for name, text in batch]
            scores = self._model.predict_proba(content)[:, 1]
        except Exception as exc:
            raise ModelUnavailable("Le pipeline ML a refusé une entrée valide.") from exc
        threshold = self.manifest.get("selected_threshold")
        warning = (
            "Score continu non calibré d’association historique au niveau fichier; "
            "il ne confirme pas un bug actuel/futur et ne localise pas une ligne."
        )
        results = []
        for name, score in zip(names, scores, strict=True):
            value = float(score)
            results.append(
                {
                    "file_id": name,
                    "risk_score": value,
                    "score_kind": "non-calibrated historical file-level defect association score",
                    "risk_class": (
                        "historical_risk_elevated"
                        if threshold is not None and value >= threshold
                        else "historical_risk_lower"
                        if threshold is not None
                        else None
                    ),
                    "threshold": threshold,
                    "warning": warning,
                }
            )
        return results
