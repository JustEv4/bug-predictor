from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import stat
import struct
import zipfile
import zlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin, urlparse

from flask import Request


@dataclass(frozen=True)
class SourceFile:
    path: str
    content: str


class InputError(ValueError):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def _limits(config) -> tuple[int, int, int, int, int]:
    return (
        int(config["MAX_SOURCE_BYTES"]),
        int(config["MAX_ARCHIVE_BYTES"]),
        int(config["MAX_PY_FILES"]),
        int(config["MAX_TOTAL_UNCOMPRESSED_BYTES"]),
        int(config["MAX_COMPRESSION_RATIO"]),
    )


def _decode_source(raw: bytes, filename: str, max_source: int) -> str:
    if len(raw) > max_source:
        raise InputError("SOURCE_TOO_LARGE", f"{filename}: source Python trop volumineuse.", 413)
    try:
        content = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise InputError("INVALID_ENCODING", f"{filename}: le fichier doit être encodé en UTF-8.") from exc
    if not content.strip():
        raise InputError("EMPTY_SOURCE", f"{filename}: le contenu est vide.")
    return content


def _safe_archive_path(name: str) -> str:
    if not name or "\\" in name or "\x00" in name:
        raise InputError("UNSAFE_ARCHIVE_PATH", "L’archive contient un chemin de fichier invalide.")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise InputError("UNSAFE_ARCHIVE_PATH", "L’archive contient un chemin absolu ou traversant.")
    if re.match(r"^[A-Za-z]:", name):
        raise InputError("UNSAFE_ARCHIVE_PATH", "Les chemins Windows ne sont pas autorisés dans le ZIP.")
    normalized = path.as_posix()
    if len(normalized) > 240:
        raise InputError("UNSAFE_ARCHIVE_PATH", "Le chemin d’un fichier ZIP dépasse la limite autorisée.")
    return normalized


def _parse_zip(raw: bytes, archive_name: str, config) -> list[SourceFile]:
    max_source, max_archive, max_count, max_total, max_ratio = _limits(config)
    if len(raw) > max_archive:
        raise InputError("ARCHIVE_TOO_LARGE", "Archive trop volumineuse (limite 50 Mo).", 413)
    sources: list[SourceFile] = []
    seen: set[str] = set()
    total_uncompressed = 0
    try:
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            members = archive.infolist()
            max_entries = int(config.get("MAX_ZIP_ENTRIES", 5_000))
            if len(members) > max_entries:
                raise InputError("TOO_MANY_ARCHIVE_ENTRIES", f"Maximum {max_entries} entrées par archive ZIP.")
            python_members = [m for m in members if not m.is_dir() and m.filename.lower().endswith(".py")]
            if len(python_members) > max_count:
                raise InputError("TOO_MANY_FILES", f"Maximum {max_count} fichiers Python par archive.")
            for member in python_members:
                relative = _safe_archive_path(member.filename)
                if relative in seen:
                    raise InputError("DUPLICATE_ARCHIVE_PATH", "L’archive contient des chemins Python en double.")
                seen.add(relative)
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise InputError("UNSAFE_ARCHIVE_ENTRY", "Les liens symboliques dans un ZIP sont refusés.")
                if member.file_size > max_source:
                    raise InputError("SOURCE_TOO_LARGE", f"{relative}: source Python trop volumineuse.", 413)
                if member.compress_size == 0 and member.file_size > 0:
                    raise InputError("ZIP_BOMB_SUSPECTED", "Archive à ratio de compression invalide.")
                ratio = member.file_size / max(member.compress_size, 1)
                if ratio > max_ratio:
                    raise InputError("ZIP_BOMB_SUSPECTED", "Ratio de compression ZIP excessif.")
                total_uncompressed += member.file_size
                if total_uncompressed > max_total:
                    raise InputError("ZIP_EXPANDED_TOO_LARGE", "Le contenu total décompressé dépasse la limite.", 413)
                with archive.open(member) as stream:
                    data = stream.read(max_source + 1)
                sources.append(SourceFile(relative, _decode_source(data, relative, max_source)))
    except InputError:
        raise
    except (
        zipfile.BadZipFile,
        OSError,
        RuntimeError,
        NotImplementedError,
        EOFError,
        ValueError,
        struct.error,
        zlib.error,
    ) as exc:
        raise InputError("INVALID_ZIP", "Le fichier ZIP est invalide ou illisible.") from exc
    if not sources:
        raise InputError("NO_PYTHON_FILES", "Aucun fichier .py admissible n’a été trouvé dans l’archive.")
    return sources


def _resolve_public_host(hostname: str) -> list[str]:
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise InputError("GITHUB_UNAVAILABLE", "Le dépôt public ne peut pas être résolu.", 502) from exc
    if not addresses:
        raise InputError("GITHUB_UNAVAILABLE", "Le dépôt public ne peut pas être résolu.", 502)
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if not ip.is_global:
            raise InputError("GITHUB_URL_FORBIDDEN", "Les adresses IP privées ou réservées sont interdites.", 403)
    return sorted(addresses)


def _parse_github_url(value: str):
    try:
        parsed = urlparse(value)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError as exc:
        raise InputError("INVALID_GITHUB_URL", "L’URL GitHub est invalide.") from exc
    return parsed, host, port


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a previously validated IP without losing hostname TLS verification."""

    def __init__(self, hostname: str, address: str):
        super().__init__(hostname, port=443, timeout=5, context=ssl.create_default_context())
        self._pinned_address = address
        self._read_timeout = 20

    def connect(self) -> None:
        raw_socket = socket.create_connection((self._pinned_address, self.port), timeout=self.timeout)
        self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
        self.sock.settimeout(self._read_timeout)


def _safe_https_get(url: str, allowed_hosts: set[str], max_bytes: int) -> tuple[int, dict[str, str], bytes]:
    parsed, host, port = _parse_github_url(url)
    if (
        parsed.scheme != "https"
        or host not in allowed_hosts
        or port not in (None, 443)
        or parsed.username
        or parsed.password
    ):
        raise InputError("GITHUB_URL_FORBIDDEN", "Seules les URL HTTPS autorisées par GitHub sont acceptées.", 403)
    addresses = _resolve_public_host(host)
    target = parsed.path or "/"
    if parsed.query:
        target += "?" + parsed.query
    last_error: Exception | None = None
    for address in addresses:
        connection = _PinnedHTTPSConnection(host, address)
        try:
            connection.putrequest("GET", target, skip_host=True, skip_accept_encoding=True)
            connection.putheader("Host", host)
            connection.putheader("User-Agent", "BugPredictor/0.1")
            connection.putheader("Accept-Encoding", "identity")
            connection.putheader("Connection", "close")
            connection.endheaders()
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status in (301, 302, 303, 307, 308):
                return response.status, headers, b""
            declared = headers.get("content-length")
            if declared:
                try:
                    declared_size = int(declared)
                except ValueError as exc:
                    raise InputError(
                        "GITHUB_UNAVAILABLE", "GitHub a retourné une taille de réponse invalide.", 502
                    ) from exc
                if declared_size > max_bytes:
                    raise InputError("ARCHIVE_TOO_LARGE", "La réponse GitHub dépasse la limite autorisée.", 413)
            body = bytearray()
            while True:
                chunk = response.read(min(256 * 1024, max_bytes + 1 - len(body)))
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise InputError("ARCHIVE_TOO_LARGE", "La réponse GitHub dépasse la limite autorisée.", 413)
            return response.status, headers, bytes(body)
        except InputError:
            raise
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            last_error = exc
        finally:
            connection.close()
    raise InputError("GITHUB_UNAVAILABLE", "Le dépôt public n’est pas accessible.", 502) from last_error


def _download_github_snapshot(url: str, config) -> bytes:
    max_archive = int(config["MAX_ARCHIVE_BYTES"])
    allowed_hosts = {"github.com", "api.github.com", "codeload.github.com", "codeload.githubusercontent.com"}
    current = url

    parsed, host, port = _parse_github_url(current)
    repo_match = re.fullmatch(r"/([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9_.-]+)/?", parsed.path)
    if host == "github.com" and repo_match:
        owner, repo = repo_match.groups()
        if (
            repo in (".", "..")
            or parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or port not in (None, 443)
            or parsed.query
            or parsed.fragment
        ):
            raise InputError("GITHUB_URL_FORBIDDEN", "L’URL du dépôt GitHub public est invalide.", 403)
        repo = repo.removesuffix(".git")
        metadata_status, _metadata_headers, metadata_body = _safe_https_get(
            f"https://api.github.com/repos/{owner}/{repo}", {"api.github.com"}, 1_000_000
        )
        if metadata_status != 200:
            raise InputError("GITHUB_UNAVAILABLE", "Le dépôt GitHub est introuvable, privé ou indisponible.", 502)
        try:
            default_branch = json.loads(metadata_body).get("default_branch")
        except (json.JSONDecodeError, AttributeError) as exc:
            raise InputError("GITHUB_UNAVAILABLE", "GitHub a retourné des métadonnées invalides.", 502) from exc
        if not isinstance(default_branch, str) or not default_branch or len(default_branch) > 255:
            raise InputError("GITHUB_UNAVAILABLE", "La branche par défaut du dépôt est invalide.", 502)
        current = f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{quote(default_branch, safe='/')}"

    for redirect_index in range(4):
        parsed, host, port = _parse_github_url(current)
        if (
            parsed.scheme != "https"
            or host not in allowed_hosts
            or parsed.username
            or parsed.password
            or port not in (None, 443)
            or parsed.fragment
        ):
            raise InputError("GITHUB_URL_FORBIDDEN", "Seules les archives HTTPS publiques GitHub sont autorisées.", 403)
        status, headers, body = _safe_https_get(current, allowed_hosts, max_archive)
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location")
            if not location or redirect_index == 3:
                raise InputError("GITHUB_REDIRECT_LIMIT", "Trop de redirections vers l’archive GitHub.", 502)
            current = urljoin(current, location)
            continue
        if status != 200:
            raise InputError("GITHUB_UNAVAILABLE", "GitHub n’a pas fourni le snapshot demandé.", 502)
        return body
    raise InputError("GITHUB_REDIRECT_LIMIT", "Trop de redirections vers l’archive GitHub.", 502)


def _uploaded_filename(filename: str) -> str:
    clean = filename.replace("\\", "/").split("/")[-1]
    if not clean or not clean.lower().endswith(".py") or clean in (".", ".."):
        raise InputError("UNSUPPORTED_FILE", "Seuls les fichiers .py sont acceptés.")
    return clean[:240]


def parse_request_sources(request: Request, config) -> tuple[str, list[SourceFile]]:
    max_source, max_archive, _, _, _ = _limits(config)
    if request.is_json:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise InputError("INVALID_JSON", "Le corps JSON doit être un objet.")
        if "source" in payload:
            name = _uploaded_filename(str(payload.get("filename") or "pasted.py"))
            source = payload.get("source")
            if not isinstance(source, str):
                raise InputError("INVALID_SOURCE", "Le champ source doit être du texte.")
            raw = source.encode("utf-8")
            return "code", [SourceFile(name, _decode_source(raw, name, max_source))]
        if "github_url" in payload:
            url = payload.get("github_url")
            if not isinstance(url, str) or len(url) > 2048:
                raise InputError("INVALID_GITHUB_URL", "L’URL GitHub est invalide.")
            archive_bytes = _download_github_snapshot(url, config)
            return "github_snapshot", _parse_zip(archive_bytes, "github.zip", config)
        raise InputError("INVALID_REQUEST", "Fournissez source ou github_url dans le JSON.")

    file_list = request.files.getlist("files") or request.files.getlist("file")
    if not file_list:
        raise InputError("MISSING_FILE", "Aucun fichier n’a été reçu.")
    if len(file_list) == 1 and file_list[0].filename and file_list[0].filename.lower().endswith(".zip"):
        archive = file_list[0].read(max_archive + 1)
        return "zip", _parse_zip(archive, file_list[0].filename, config)
    if len(file_list) > int(config["MAX_PY_FILES"]):
        raise InputError("TOO_MANY_FILES", f"Maximum {config['MAX_PY_FILES']} fichiers Python par analyse.")
    sources: list[SourceFile] = []
    seen: set[str] = set()
    for uploaded in file_list:
        name = _uploaded_filename(uploaded.filename or "")
        if name in seen:
            raise InputError("DUPLICATE_FILENAME", "Les fichiers .py doivent avoir des noms uniques.")
        seen.add(name)
        raw = uploaded.read(max_source + 1)
        sources.append(SourceFile(name, _decode_source(raw, name, max_source)))
    if not sources:
        raise InputError("NO_PYTHON_FILES", "Aucun fichier .py admissible n’a été reçu.")
    return "python_files", sources
