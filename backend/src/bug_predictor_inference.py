from pathlib import Path
from io import BytesIO
from urllib.parse import urlparse
import hashlib
import zipfile
import joblib
import requests

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "bug_predictor_pipeline.joblib"
MANIFEST_PATH = Path(__file__).resolve().parents[1] / "models" / "model_manifest.json"
MAX_SOURCE_BYTES = 2_000_000
MAX_ARCHIVE_BYTES = 50_000_000
MAX_PY_FILES = 500


def _load_contract():
    if not MODEL_PATH.is_file() or not MANIFEST_PATH.is_file():
        raise FileNotFoundError("Modèle ou manifeste manquant; exécutez le notebook BUG-29.")
    import json
    return joblib.load(MODEL_PATH), json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def normalize_python_source(source, filename="file.py"):
    # Normalise un fichier Python sans l’exécuter et sans utiliser son historique.
    if not str(filename).lower().endswith(".py"):
        raise ValueError("Seuls les fichiers .py sont acceptés.")
    if isinstance(source, bytes):
        if len(source) > MAX_SOURCE_BYTES:
            raise ValueError("Fichier trop volumineux.")
        text = source.decode("utf-8", errors="strict")
    elif isinstance(source, str):
        text = source
    else:
        raise TypeError("source doit être du texte UTF-8 ou des octets UTF-8.")
    if not text.strip():
        raise ValueError("Le contenu du fichier est vide.")
    if len(text.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError("Fichier trop volumineux.")
    return text


def score_python_source(source, file_id=""):
    model, manifest = _load_contract()
    normalized = normalize_python_source(source)
    score = float(model.predict_proba([normalized])[0, 1])
    if not file_id:
        file_id = "file-" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]
    threshold = manifest.get("selected_threshold")
    return {
        "file_id": str(file_id),
        "risk_score": score,
        "score_kind": "non-calibrated model score for historical file-level defect association",
        "risk_class": ("historical_risk_elevated" if score >= threshold else "historical_risk_lower") if threshold is not None else None,
        "threshold": threshold,
        "warning": "This score is not certainty of a current/future bug and does not locate a buggy line.",
    }


def score_python_file(path):
    path = Path(path)
    if path.suffix.lower() != ".py":
        raise ValueError("Seuls les fichiers .py sont acceptés.")
    return score_python_source(path.read_bytes(), file_id=path.name)


def score_zip_bytes(archive_bytes, archive_id="uploaded-zip"):
    # Score les .py d’une archive ZIP; ignore les autres fichiers et aucun git log n’est lu.
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ValueError("Archive trop volumineuse.")
    results = []
    with zipfile.ZipFile(BytesIO(archive_bytes)) as archive:
        members = [m for m in archive.infolist() if not m.is_dir() and m.filename.lower().endswith(".py")]
        if len(members) > MAX_PY_FILES:
            raise ValueError(f"Trop de fichiers Python dans l’archive (max {MAX_PY_FILES}).")
        for member in members:
            # Reject path traversal; files are read in memory and never extracted.
            parts = Path(member.filename).parts
            if member.file_size > MAX_SOURCE_BYTES or ".." in parts or Path(member.filename).is_absolute():
                continue
            content = archive.read(member)
            results.append(score_python_source(content, file_id=f"{archive_id}:{member.filename}"))
    return results


def score_github_snapshot_zip(public_archive_url):
    # Download a public repository snapshot ZIP supplied by the caller; never fetches commits/history.
    parsed = urlparse(public_archive_url)
    if parsed.scheme != "https" or parsed.hostname not in {"github.com", "codeload.github.com"}:
        raise ValueError("Utilisez une URL HTTPS d’archive publique github.com ou codeload.github.com.")
    response = requests.get(public_archive_url, timeout=60, stream=True)
    response.raise_for_status()
    if urlparse(response.url).hostname not in {"github.com", "codeload.github.com"}:
        raise ValueError("La redirection ne pointe pas vers une archive GitHub autorisée.")
    data = bytearray()
    for chunk in response.iter_content(chunk_size=1024*1024):
        data.extend(chunk)
        if len(data) > MAX_ARCHIVE_BYTES:
            raise ValueError("Archive GitHub trop volumineuse.")
    return score_zip_bytes(bytes(data), archive_id="github-snapshot")
