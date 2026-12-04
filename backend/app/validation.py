from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
import stat
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from typing import Iterable
from urllib.parse import quote, urljoin, urlsplit


@dataclass(frozen=True)
class ImportLimits:
    """Resource ceilings applied before any source is returned to an application."""

    max_source_bytes: int = 2_000_000
    max_archive_bytes: int = 50_000_000
    max_python_files: int = 500
    max_total_source_bytes: int = 100_000_000
    max_zip_entries: int = 5_000
    max_total_uncompressed_bytes: int = 100_000_000
    max_compression_ratio: int = 200
    max_path_chars: int = 240

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")


DEFAULT_IMPORT_LIMITS = ImportLimits()


@dataclass(frozen=True)
class SourceFile:
    """A relative source path and UTF-8 text; content is never executed."""

    path: str
    content: str


class InputError(ValueError):
    """A safe, stable error suitable for conversion to an API response."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _validate_relative_python_path(name: str, limits: ImportLimits) -> str:
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        raise InputError("UNSAFE_SOURCE_PATH", "Le chemin du fichier Python est invalide.")
    if not name.isprintable() or any(unicodedata.category(char) in {"Cc", "Cs"} for char in name):
        raise InputError("UNSAFE_SOURCE_PATH", "Le chemin du fichier Python contient des caractères interdits.")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ":" in name:
        raise InputError("UNSAFE_SOURCE_PATH", "Les chemins absolus ou Windows ne sont pas autorisés.")
    raw_parts = name.split("/")
    if any(part in {"", ".", ".."} for part in raw_parts):
        raise InputError("UNSAFE_SOURCE_PATH", "Le chemin du fichier Python contient un segment interdit.")
    path = PurePosixPath(name)
    normalized = path.as_posix()
    if path.is_absolute() or normalized != name or len(normalized) > limits.max_path_chars:
        raise InputError("UNSAFE_SOURCE_PATH", "Le chemin du fichier Python n’est pas canonique ou est trop long.")
    if not normalized.lower().endswith(".py"):
        raise InputError("UNSUPPORTED_FILE", "Seuls les fichiers .py sont acceptés.")
    return normalized


def decode_python_source(name: str, raw: bytes, limits: ImportLimits = DEFAULT_IMPORT_LIMITS) -> SourceFile:
    """Validate size/encoding and return Python source as text, without importing it."""
    safe_path = _validate_relative_python_path(name, limits)
    if not isinstance(raw, bytes):
        raise InputError("INVALID_SOURCE", "Le contenu du fichier doit être binaire UTF-8.")
    if len(raw) > limits.max_source_bytes:
        raise InputError("SOURCE_TOO_LARGE", "Le fichier Python dépasse la taille maximale autorisée.", 413)
    try:
        content = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise InputError("INVALID_ENCODING", "Le fichier Python doit être encodé en UTF-8.") from exc
    if not content.strip():
        raise InputError("EMPTY_SOURCE", "Le fichier Python ne contient aucun code.")
    return SourceFile(safe_path, content)


def parse_python_uploads(
    files: Iterable[tuple[str, bytes]], limits: ImportLimits = DEFAULT_IMPORT_LIMITS
) -> list[SourceFile]:
    """Validate individually uploaded `.py` files while preserving safe relative paths."""
    sources: list[SourceFile] = []
    seen: set[str] = set()
    total_source_bytes = 0
    for filename, raw in files:
        if len(sources) >= limits.max_python_files:
            raise InputError("TOO_MANY_FILES", "Le nombre maximal de fichiers Python est dépassé.")
        safe_path = _validate_relative_python_path(filename, limits)
        if not isinstance(raw, bytes):
            raise InputError("INVALID_SOURCE", "Le contenu du fichier doit être binaire UTF-8.")
        if len(raw) > limits.max_source_bytes:
            raise InputError("SOURCE_TOO_LARGE", "Le fichier Python dépasse la taille maximale autorisée.", 413)
        key = unicodedata.normalize("NFC", safe_path).casefold()
        if key in seen:
            raise InputError("DUPLICATE_SOURCE_PATH", "Plusieurs fichiers utilisent le même chemin.")
        seen.add(key)
        total_source_bytes += len(raw)
        if total_source_bytes > limits.max_total_source_bytes:
            raise InputError("UPLOAD_TOO_LARGE", "Le contenu total des fichiers dépasse la limite autorisée.", 413)
        sources.append(decode_python_source(safe_path, raw, limits))
    if not sources:
        raise InputError("NO_PYTHON_FILES", "Aucun fichier Python admissible n’a été fourni.")
    return sources


def _safe_archive_path(name: str, limits: ImportLimits) -> str:
    return _validate_relative_python_path(name, limits)


def parse_zip_archive(raw: bytes, limits: ImportLimits = DEFAULT_IMPORT_LIMITS) -> list[SourceFile]:
    """Read Python files from a ZIP in memory; never extract members to the filesystem."""
    if not isinstance(raw, bytes):
        raise InputError("INVALID_ZIP", "L’archive doit être fournie sous forme binaire.")
    if len(raw) > limits.max_archive_bytes:
        raise InputError("ARCHIVE_TOO_LARGE", "L’archive dépasse la taille maximale autorisée.", 413)

    sources: list[SourceFile] = []
    seen: set[str] = set()
    total_uncompressed = 0
    try:
        with zipfile.ZipFile(BytesIO(raw), mode="r") as archive:
            members = archive.infolist()
            if len(members) > limits.max_zip_entries:
                raise InputError("TOO_MANY_ARCHIVE_ENTRIES", "Le nombre maximal d’entrées ZIP est dépassé.")
            python_members = [
                member for member in members if not member.is_dir() and member.filename.lower().endswith(".py")
            ]
            if len(python_members) > limits.max_python_files:
                raise InputError("TOO_MANY_FILES", "Le nombre maximal de fichiers Python est dépassé.")

            for member in python_members:
                safe_path = _safe_archive_path(member.filename, limits)
                collision_key = unicodedata.normalize("NFC", safe_path).casefold()
                if collision_key in seen:
                    raise InputError("DUPLICATE_SOURCE_PATH", "L’archive contient des chemins Python ambigus.")
                seen.add(collision_key)

                mode = member.external_attr >> 16
                file_type = stat.S_IFMT(mode)
                if stat.S_ISLNK(mode) or file_type not in {0, stat.S_IFREG}:
                    raise InputError("UNSAFE_ARCHIVE_ENTRY", "Les liens symboliques et fichiers spéciaux sont refusés.")
                if member.flag_bits & 0x1:
                    raise InputError("ENCRYPTED_ARCHIVE_ENTRY", "Les entrées ZIP chiffrées ne sont pas acceptées.")
                if member.file_size < 0 or member.compress_size < 0:
                    raise InputError("INVALID_ZIP", "Les métadonnées d’une entrée ZIP sont invalides.")
                if member.file_size > limits.max_source_bytes:
                    raise InputError("SOURCE_TOO_LARGE", "Un fichier Python de l’archive dépasse la limite.", 413)
                if member.compress_size == 0 and member.file_size > 0:
                    raise InputError("ZIP_BOMB_SUSPECTED", "Le ratio de compression de l’archive est invalide.")
                ratio = member.file_size / max(member.compress_size, 1)
                if ratio > limits.max_compression_ratio:
                    raise InputError("ZIP_BOMB_SUSPECTED", "Le ratio de compression ZIP dépasse la limite.")
                total_uncompressed += member.file_size
                if total_uncompressed > limits.max_total_uncompressed_bytes:
                    raise InputError("ZIP_EXPANDED_TOO_LARGE", "Le contenu décompressé dépasse la limite.", 413)

                with archive.open(member, mode="r") as stream:
                    data = stream.read(limits.max_source_bytes + 1)
                if len(data) > limits.max_source_bytes:
                    raise InputError("SOURCE_TOO_LARGE", "Un fichier Python de l’archive dépasse la limite.", 413)
                if len(data) != member.file_size:
                    raise InputError("INVALID_ZIP", "La taille réelle d’une entrée ne correspond pas aux métadonnées.")
                sources.append(decode_python_source(safe_path, data, limits))
    except InputError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        RuntimeError,
        NotImplementedError,
        EOFError,
        ValueError,
        zlib.error,
    ) as exc:
        raise InputError("INVALID_ZIP", "L’archive ZIP est invalide ou illisible.") from exc

    if not sources:
        raise InputError("NO_PYTHON_FILES", "L’archive ne contient aucun fichier .py admissible.")
    return sources


def validate_github_repository_url(value: str) -> tuple[str, str]:
    """Accept only a public GitHub repository URL, not arbitrary HTTPS destinations."""
    if not isinstance(value, str) or len(value) > 2048:
        raise InputError("INVALID_GITHUB_URL", "L’URL du dépôt GitHub est invalide.")
    if any(char.isspace() or ord(char) < 33 or ord(char) > 126 for char in value):
        raise InputError("INVALID_GITHUB_URL", "L’URL du dépôt GitHub contient des caractères interdits.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise InputError("INVALID_GITHUB_URL", "L’URL du dépôt GitHub est mal formée.") from exc

    path = parsed.path[1:] if parsed.path.startswith("/") else parsed.path
    if path.endswith("/"):
        path = path[:-1]
    owner_repo = path.split("/")
    if len(owner_repo) != 2:
        raise InputError("INVALID_GITHUB_URL", "L’URL doit désigner un dépôt GitHub owner/repo.")
    owner, repo = owner_repo
    if repo.endswith(".git"):
        repo = repo[:-4]
    valid_owner = bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", owner))
    valid_repo = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", repo))
    if (
        parsed.scheme.lower() != "https"
        or parsed.hostname is None
        or parsed.hostname.lower() != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
        or "%" in parsed.path
        or not valid_owner
        or not valid_repo
    ):
        raise InputError("INVALID_GITHUB_URL", "Seules les URL HTTPS canoniques github.com/owner/repo sont acceptées.")
    return owner, repo


def _resolve_public_addresses(hostname: str) -> list[str]:
    try:
        records = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise InputError("GITHUB_UNAVAILABLE", "Le domaine GitHub ne peut pas être résolu.", 502) from exc
    addresses = {record[4][0].split("%", 1)[0] for record in records}
    if not addresses:
        raise InputError("GITHUB_UNAVAILABLE", "Le domaine GitHub ne peut pas être résolu.", 502)
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise InputError("GITHUB_UNAVAILABLE", "GitHub a fourni une adresse réseau invalide.", 502) from exc
        if not ip.is_global:
            raise InputError("GITHUB_URL_FORBIDDEN", "Les adresses privées ou réservées sont interdites.", 403)
    return sorted(addresses)


def _validate_https_target(url: str, allowed_hosts: set[str]) -> tuple[object, str]:
    if not isinstance(url, str) or len(url) > 4096 or any(ord(char) < 33 or ord(char) > 126 for char in url):
        raise InputError("GITHUB_URL_FORBIDDEN", "L’URL distante contient des caractères interdits.", 403)
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise InputError("GITHUB_URL_FORBIDDEN", "L’URL distante est mal formée.", 403) from exc
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme.lower() != "https"
        or host not in allowed_hosts
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.fragment
    ):
        raise InputError("GITHUB_URL_FORBIDDEN", "La destination distante HTTPS n’est pas autorisée.", 403)
    return parsed, host


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a DNS-validated IP while retaining certificate hostname checks."""

    def __init__(self, hostname: str, address: str, connect_timeout: float = 5.0, read_timeout: float = 20.0):
        super().__init__(hostname, port=443, timeout=connect_timeout, context=ssl.create_default_context())
        self._pinned_address = address
        self._read_timeout = read_timeout

    def connect(self) -> None:
        raw_socket = socket.create_connection((self._pinned_address, self.port), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
            self.sock.settimeout(self._read_timeout)
        except Exception:
            raw_socket.close()
            raise


def _safe_https_get(url: str, allowed_hosts: set[str], max_bytes: int) -> tuple[int, dict[str, str], bytes]:
    parsed, host = _validate_https_target(url, allowed_hosts)
    addresses = _resolve_public_addresses(host)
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
            connection.putheader("Accept", "application/vnd.github+json, application/zip, */*")
            connection.putheader("Accept-Encoding", "identity")
            connection.putheader("Connection", "close")
            connection.endheaders()
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status in {301, 302, 303, 307, 308}:
                return response.status, headers, b""

            declared_length = headers.get("content-length")
            if declared_length is not None:
                try:
                    declared = int(declared_length)
                except ValueError as exc:
                    raise InputError("GITHUB_INVALID_RESPONSE", "GitHub a retourné une taille invalide.", 502) from exc
                if declared < 0 or declared > max_bytes:
                    raise InputError("ARCHIVE_TOO_LARGE", "La réponse GitHub dépasse la limite.", 413)

            body = bytearray()
            while True:
                chunk = response.read(min(256 * 1024, max_bytes + 1 - len(body)))
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise InputError("ARCHIVE_TOO_LARGE", "La réponse GitHub dépasse la limite.", 413)
            return response.status, headers, bytes(body)
        except InputError:
            raise
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            last_error = exc
        finally:
            connection.close()
    raise InputError("GITHUB_UNAVAILABLE", "Le dépôt GitHub n’est pas accessible.", 502) from last_error


def _get_following_redirects(
    url: str,
    allowed_hosts: set[str],
    max_bytes: int,
    max_redirects: int = 3,
) -> tuple[int, dict[str, str], bytes]:
    current = url
    for redirect_count in range(max_redirects + 1):
        status, headers, body = _safe_https_get(current, allowed_hosts, max_bytes)
        if status not in {301, 302, 303, 307, 308}:
            return status, headers, body
        location = headers.get("location")
        if not location or redirect_count >= max_redirects:
            raise InputError("GITHUB_REDIRECT_LIMIT", "La limite de redirections GitHub est dépassée.", 502)
        current = urljoin(current, location)
        _validate_https_target(current, allowed_hosts)
    raise InputError("GITHUB_REDIRECT_LIMIT", "La limite de redirections GitHub est dépassée.", 502)


def download_github_snapshot(url: str, limits: ImportLimits = DEFAULT_IMPORT_LIMITS) -> bytes:
    """Fetch only a public GitHub repository snapshot over pinned, bounded HTTPS."""
    owner, repo = validate_github_repository_url(url)
    api_hosts = {"api.github.com"}
    status, _headers, metadata = _get_following_redirects(
        f"https://api.github.com/repos/{owner}/{repo}", api_hosts, max_bytes=1_000_000
    )
    if status != 200:
        # Do not reveal whether a private repository exists.
        raise InputError("GITHUB_REPOSITORY_UNAVAILABLE", "Le dépôt public est introuvable ou indisponible.", 404)
    try:
        payload = json.loads(metadata.decode("utf-8"))
        branch = payload.get("default_branch") if isinstance(payload, dict) else None
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise InputError("GITHUB_INVALID_RESPONSE", "Les métadonnées GitHub sont invalides.", 502) from exc
    if (
        not isinstance(branch, str)
        or not branch
        or len(branch) > 255
        or any(ord(char) < 33 or unicodedata.category(char) in {"Cc", "Cs"} for char in branch)
        or any(part in {"", ".", ".."} for part in branch.split("/"))
    ):
        raise InputError("GITHUB_INVALID_RESPONSE", "La branche par défaut du dépôt est invalide.", 502)

    encoded_branch = "/".join(quote(part, safe="") for part in branch.split("/"))
    archive_url = f"https://codeload.github.com/{owner}/{repo}/zip/refs/heads/{encoded_branch}"
    archive_hosts = {"codeload.github.com", "codeload.githubusercontent.com"}
    status, _headers, archive = _get_following_redirects(
        archive_url, archive_hosts, max_bytes=limits.max_archive_bytes
    )
    if status != 200:
        raise InputError("GITHUB_SNAPSHOT_UNAVAILABLE", "GitHub n’a pas fourni l’archive du dépôt.", 502)
    return archive


def import_github_repository(url: str, limits: ImportLimits = DEFAULT_IMPORT_LIMITS) -> list[SourceFile]:
    """Fetch and validate a public repository snapshot; returned code remains inert text."""
    return parse_zip_archive(download_github_snapshot(url, limits), limits)
