"""Exploratory inference adapter with explicit artifact trust and bounded input handling.

No model is shipped with this module. Loading a pickle/joblib artifact requires an
independent SHA-256 trust anchor provided through BUGPREDICTOR_MODEL_SHA256.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
import stat
import zipfile
from io import BytesIO
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlparse

DEFAULT_MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
MODEL_PATH = Path(os.environ.get("BUGPREDICTOR_MODEL_PATH", DEFAULT_MODEL_DIR / "bug_predictor_pipeline.joblib"))
MANIFEST_PATH = Path(os.environ.get("BUGPREDICTOR_MODEL_MANIFEST", DEFAULT_MODEL_DIR / "model_manifest.json"))
TRUSTED_MODEL_SHA256 = os.environ.get("BUGPREDICTOR_MODEL_SHA256", "").strip().lower()
MAX_SOURCE_BYTES = 2_000_000
MAX_ARCHIVE_BYTES = 50_000_000
MAX_TOTAL_UNCOMPRESSED_BYTES = 100_000_000
MAX_PY_FILES = 500
MAX_ZIP_ENTRIES = 5_000
MAX_COMPRESSION_RATIO = 200
GITHUB_HOSTS = {"github.com", "codeload.github.com"}


def _load_contract():
    """Load an artifact only after validating it against a separately managed checksum."""
    if len(TRUSTED_MODEL_SHA256) != 64:
        raise RuntimeError("Chargement désactivé : configurez BUGPREDICTOR_MODEL_SHA256 depuis une source distincte.")
    try:
        int(TRUSTED_MODEL_SHA256, 16)
    except ValueError as exc:
        raise RuntimeError("BUGPREDICTOR_MODEL_SHA256 doit être un SHA-256 hexadécimal.") from exc
    if not MODEL_PATH.is_file() or not MANIFEST_PATH.is_file():
        raise FileNotFoundError("Artefact modèle ou manifeste manquant; aucun modèle n’est inclus dans le dépôt.")

    actual = hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest()
    if actual != TRUSTED_MODEL_SHA256:
        raise RuntimeError("L’empreinte du modèle ne correspond pas à l’ancre de confiance configurée.")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("artifact_sha256") != actual:
        raise RuntimeError("L’empreinte déclarée dans le manifeste diffère du modèle vérifié.")

    # joblib/pickle can execute code: never move this call before both checksum checks.
    import joblib

    model = joblib.load(MODEL_PATH)
    if not callable(getattr(model, "predict_proba", None)):
        raise RuntimeError("Le pipeline vérifié ne fournit pas predict_proba.")
    return model, manifest


def normalize_python_source(source, filename="file.py"):
    """Validate a Python filename and UTF-8 source without importing or executing it."""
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
    return {
        "file_id": str(file_id),
        "risk_score": score,
        "score_kind": manifest.get(
            "score_semantics", "non-calibrated model score for historical file-level defect association"
        ),
        "warning": (
            "Score exploratoire non calibré d’association historique au niveau fichier; "
            "ce n’est ni une probabilité fiable ni une preuve de bug actuel/futur."
        ),
    }


def score_python_file(path):
    path = Path(path)
    if path.suffix.lower() != ".py":
        raise ValueError("Seuls les fichiers .py sont acceptés.")
    return score_python_source(path.read_bytes(), file_id=path.name)


def _safe_member_name(name: str) -> bool:
    if not name or "\\" in name or "\x00" in name:
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and all(part not in ("", ".", "..") for part in path.parts)


def score_zip_bytes(archive_bytes, archive_id="uploaded-zip"):
    """Score bounded ZIP entries in memory; never extracts archive paths."""
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ValueError("Archive trop volumineuse.")
    results = []
    total_uncompressed = 0
    seen_paths = set()
    try:
        with zipfile.ZipFile(BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            if len(members) > MAX_ZIP_ENTRIES:
                raise ValueError("Trop d’entrées dans l’archive.")
            for member in members:
                if not member.is_dir():
                    total_uncompressed += member.file_size
                    if total_uncompressed > MAX_TOTAL_UNCOMPRESSED_BYTES:
                        raise ValueError("Le contenu total décompressé dépasse la limite autorisée.")
            python_members = [m for m in members if not m.is_dir() and m.filename.lower().endswith(".py")]
            if len(python_members) > MAX_PY_FILES:
                raise ValueError(f"Trop de fichiers Python dans l’archive (max {MAX_PY_FILES}).")
            for member in python_members:
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode) or not _safe_member_name(member.filename):
                    raise ValueError("L’archive contient un chemin dangereux ou un lien symbolique.")
                if member.filename in seen_paths:
                    raise ValueError("L’archive contient des chemins Python dupliqués.")
                seen_paths.add(member.filename)
                if member.file_size > MAX_SOURCE_BYTES:
                    raise ValueError("Fichier Python trop volumineux dans l’archive.")
                if member.compress_size == 0 and member.file_size > 0:
                    raise ValueError("Ratio de compression ZIP invalide.")
                if member.file_size / max(member.compress_size, 1) > MAX_COMPRESSION_RATIO:
                    raise ValueError("Ratio de compression ZIP excessif.")
                content = archive.read(member)
                results.append(score_python_source(content, file_id=f"{archive_id}:{member.filename}"))
    except zipfile.BadZipFile as exc:
        raise ValueError("Archive ZIP invalide.") from exc
    return results


def _validate_public_host(hostname: str) -> None:
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise ValueError("L’hôte GitHub ne peut pas être résolu.") from exc
    if not addresses or any(not ipaddress.ip_address(address.split("%", 1)[0]).is_global for address in addresses):
        raise ValueError("Les adresses IP privées ou réservées sont interdites.")


def score_github_snapshot_zip(public_archive_url):
    """Download public GitHub snapshots, validating each redirect before following it."""
    import requests

    current = public_archive_url
    data = bytearray()
    for redirect_count in range(4):
        parsed = urlparse(current)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in GITHUB_HOSTS
            or parsed.port not in (None, 443)
            or parsed.username
            or parsed.password
            or parsed.fragment
        ):
            raise ValueError("Seules les URL HTTPS publiques GitHub autorisées sont acceptées.")
        _validate_public_host(parsed.hostname)
        # Redirect following is disabled: each Location is checked on the next loop.
        with requests.get(current, timeout=(5, 20), stream=True, allow_redirects=False) as response:
            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")
                if not location or redirect_count == 3:
                    raise ValueError("Nombre de redirections GitHub dépassé ou destination manquante.")
                current = urljoin(current, location)
                continue
            response.raise_for_status()
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if chunk:
                    data.extend(chunk)
                    if len(data) > MAX_ARCHIVE_BYTES:
                        raise ValueError("Archive GitHub trop volumineuse.")
            break
    else:
        raise ValueError("Nombre de redirections GitHub dépassé.")
    return score_zip_bytes(bytes(data), archive_id="github-snapshot")
