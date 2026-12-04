from __future__ import annotations

import io
import json
import socket
import ssl
import stat
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from app import validation
from app.validation import ImportLimits, InputError, SourceFile


class ValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.limits = ImportLimits()

    def zip_bytes(self, entries, compression=zipfile.ZIP_DEFLATED) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
            for entry in entries:
                name, content, *options = entry
                info = zipfile.ZipInfo(name)
                info.compress_type = compression
                if options and options[0] == "symlink":
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                elif options and options[0] == "special":
                    info.create_system = 3
                    info.external_attr = (stat.S_IFIFO | 0o600) << 16
                elif options and options[0] == "encrypted":
                    info.flag_bits |= 0x1
                archive.writestr(info, content)
        return buffer.getvalue()

    def assert_input_error(self, code: str, callable_, *args, **kwargs) -> InputError:
        with self.assertRaises(InputError) as caught:
            callable_(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_source_is_decoded_as_text_and_never_executed(self) -> None:
        import os
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "must-not-be-created"
            source = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
            parsed = validation.decode_python_source("src/demo.py", source.encode(), self.limits)
            self.assertEqual(parsed, SourceFile("src/demo.py", source))
            self.assertFalse(os.path.exists(marker))

    def test_source_requires_utf8_and_nonempty_content(self) -> None:
        self.assert_input_error("INVALID_ENCODING", validation.decode_python_source, "bad.py", b"\xff", self.limits)
        self.assert_input_error("EMPTY_SOURCE", validation.decode_python_source, "empty.py", b" \n", self.limits)

    def test_source_limit_is_in_bytes_and_reports_413(self) -> None:
        limits = ImportLimits(max_source_bytes=3)
        accepted = validation.decode_python_source("a.py", b"abc", limits)
        self.assertEqual(accepted.content, "abc")
        error = self.assert_input_error("SOURCE_TOO_LARGE", validation.decode_python_source, "a.py", b"abcd", limits)
        self.assertEqual(error.status, 413)
        self.assert_input_error("SOURCE_TOO_LARGE", validation.decode_python_source, "a.py", "éé".encode(), limits)

    def test_unsafe_or_ambiguous_source_paths_are_rejected(self) -> None:
        unsafe_paths = (
            "../escape.py",
            "a/../../escape.py",
            "/absolute.py",
            "C:/windows.py",
            "folder\\file.py",
            "a//b.py",
            "./dot.py",
            "a/./b.py",
            "name.py\x00",
            "bad\nname.py",
            "a" * 241 + ".py",
        )
        for path in unsafe_paths:
            with self.subTest(path=repr(path)):
                self.assert_input_error(
                    "UNSAFE_SOURCE_PATH", validation.decode_python_source, path, b"pass\n", self.limits
                )
        self.assert_input_error(
            "UNSUPPORTED_FILE", validation.decode_python_source, "not-python.txt", b"pass\n", self.limits
        )

    def test_uploaded_python_files_keep_safe_relative_paths_and_reject_collisions(self) -> None:
        files = [("src/a.py", b"pass\n"), ("src/b.PY", b"pass\n")]
        self.assertEqual([item.path for item in validation.parse_python_uploads(files)], ["src/a.py", "src/b.PY"])
        self.assert_input_error(
            "DUPLICATE_SOURCE_PATH",
            validation.parse_python_uploads,
            [("src/ReadMe.py", b"pass"), ("src/readme.PY", b"pass")],
            self.limits,
        )
        self.assert_input_error("NO_PYTHON_FILES", validation.parse_python_uploads, [], self.limits)
        self.assert_input_error(
            "TOO_MANY_FILES",
            validation.parse_python_uploads,
            [("a.py", b"pass"), ("b.py", b"pass")],
            ImportLimits(max_python_files=1),
        )
        total_limits = ImportLimits(max_source_bytes=3, max_total_source_bytes=5)
        accepted = validation.parse_python_uploads([("a.py", b"123"), ("b.py", b"45")], total_limits)
        self.assertEqual([item.content for item in accepted], ["123", "45"])
        error = self.assert_input_error(
            "UPLOAD_TOO_LARGE",
            validation.parse_python_uploads,
            [("a.py", b"123"), ("b.py", b"456")],
            total_limits,
        )
        self.assertEqual(error.status, 413)

    def test_valid_zip_reads_python_files_only_without_extraction(self) -> None:
        archive = self.zip_bytes([("project/pkg/main.py", b"print('safe text')\n"), ("README.md", b"not python")])
        with tempfile.TemporaryDirectory() as directory:
            before = set(__import__("os").listdir(directory))
            sources = validation.parse_zip_archive(archive)
            after = set(__import__("os").listdir(directory))
        self.assertEqual(sources, [SourceFile("project/pkg/main.py", "print('safe text')\n")])
        self.assertEqual(before, after)

    def test_invalid_zip_and_no_python_archive_are_controlled_errors(self) -> None:
        self.assert_input_error("INVALID_ZIP", validation.parse_zip_archive, b"not a zip")
        valid_non_python = self.zip_bytes([("README.md", b"text")])
        self.assert_input_error("NO_PYTHON_FILES", validation.parse_zip_archive, valid_non_python)
        self.assert_input_error("INVALID_ZIP", validation.parse_zip_archive, self.zip_bytes([("a.py", b"pass")])[:-8])

    def test_zip_crc_mismatch_is_a_controlled_error(self) -> None:
        archive = bytearray(self.zip_bytes([("a.py", b"print('ok')\n")], compression=zipfile.ZIP_STORED))
        local_header = archive.find(b"PK\x03\x04")
        name_length = int.from_bytes(archive[local_header + 26 : local_header + 28], "little")
        extra_length = int.from_bytes(archive[local_header + 28 : local_header + 30], "little")
        data_offset = local_header + 30 + name_length + extra_length
        archive[data_offset] ^= 1
        self.assert_input_error("INVALID_ZIP", validation.parse_zip_archive, bytes(archive))

    def test_zip_traversal_windows_and_noncanonical_paths_are_rejected(self) -> None:
        for path in ("../escape.py", "/absolute.py", "C:/drive.py", "folder\\escape.py", "a//b.py", "./dot.py"):
            with self.subTest(path=path):
                self.assert_input_error(
                    "UNSAFE_SOURCE_PATH", validation.parse_zip_archive, self.zip_bytes([(path, b"pass\n")])
                )

    def test_zip_symlinks_and_special_files_are_rejected(self) -> None:
        self.assert_input_error(
            "UNSAFE_ARCHIVE_ENTRY", validation.parse_zip_archive, self.zip_bytes([("link.py", b"target", "symlink")])
        )
        self.assert_input_error(
            "UNSAFE_ARCHIVE_ENTRY", validation.parse_zip_archive, self.zip_bytes([("pipe.py", b"data", "special")])
        )

    def test_duplicate_paths_are_rejected_even_when_case_or_unicode_differs(self) -> None:
        archive = self.zip_bytes([("src/ReadMe.py", b"pass\n"), ("src/readme.PY", b"pass\n")])
        self.assert_input_error("DUPLICATE_SOURCE_PATH", validation.parse_zip_archive, archive)

    def test_zip_invalid_encoding_and_empty_source_are_rejected(self) -> None:
        self.assert_input_error("INVALID_ENCODING", validation.parse_zip_archive, self.zip_bytes([("bad.py", b"\xff")]))
        self.assert_input_error("EMPTY_SOURCE", validation.parse_zip_archive, self.zip_bytes([("empty.py", b" \n")]))

    def test_zip_limits_cover_archive_entries_sources_and_expanded_total(self) -> None:
        archive = self.zip_bytes([("one.py", b"pass\n"), ("notes.txt", b"x")])
        self.assert_input_error(
            "ARCHIVE_TOO_LARGE", validation.parse_zip_archive, archive, ImportLimits(max_archive_bytes=1)
        )
        self.assert_input_error(
            "TOO_MANY_ARCHIVE_ENTRIES", validation.parse_zip_archive, archive, ImportLimits(max_zip_entries=1)
        )
        two_python = self.zip_bytes([("one.py", b"pass\n"), ("two.py", b"pass\n")])
        self.assert_input_error(
            "TOO_MANY_FILES", validation.parse_zip_archive, two_python, ImportLimits(max_python_files=1)
        )
        self.assert_input_error(
            "ZIP_EXPANDED_TOO_LARGE",
            validation.parse_zip_archive,
            self.zip_bytes([("one.py", b"12345"), ("two.py", b"67890")], compression=zipfile.ZIP_STORED),
            ImportLimits(max_total_uncompressed_bytes=8),
        )
        self.assert_input_error(
            "SOURCE_TOO_LARGE",
            validation.parse_zip_archive,
            self.zip_bytes([("one.py", b"1234")], compression=zipfile.ZIP_STORED),
            ImportLimits(max_source_bytes=3),
        )

    def test_zip_compression_ratio_is_bounded(self) -> None:
        archive = self.zip_bytes([("bomb.py", b"0" * 20_000)])
        self.assert_input_error(
            "ZIP_BOMB_SUSPECTED", validation.parse_zip_archive, archive, ImportLimits(max_compression_ratio=2)
        )

    def test_encrypted_zip_member_is_rejected(self) -> None:
        archive = self.zip_bytes([("locked.py", b"pass\n", "encrypted")])
        # zipfile clears the encryption bit when writing ordinary fixtures; set it in
        # both local and central headers so the parser receives a realistic flag.
        data = bytearray(archive)
        local_header = data.find(b"PK\x03\x04")
        central_header = data.find(b"PK\x01\x02")
        self.assertGreaterEqual(local_header, 0)
        self.assertGreaterEqual(central_header, 0)
        data[local_header + 6] |= 1
        data[central_header + 8] |= 1
        self.assert_input_error("ENCRYPTED_ARCHIVE_ENTRY", validation.parse_zip_archive, bytes(data))

    def test_github_repository_url_accepts_only_canonical_public_repo_shape(self) -> None:
        self.assertEqual(validation.validate_github_repository_url("https://github.com/owner/repo"), ("owner", "repo"))
        self.assertEqual(
            validation.validate_github_repository_url("https://github.com/owner/repo.git/"), ("owner", "repo")
        )
        invalid = (
            "http://github.com/owner/repo",
            "https://127.0.0.1/owner/repo",
            "https://github.com.evil.example/owner/repo",
            "https://user:pass@github.com/owner/repo",
            "https://github.com:443/owner/repo",
            "https://github.com/owner/repo?download=1",
            "https://github.com/owner/repo#fragment",
            "https://github.com/owner/repo////",
            "https://github.com/owner//repo",
            "https://github.com/owner name/repo",
            "https://github.com/owner/repo name",
            "https://github.com/%2e%2e/repo",
        )
        for url in invalid:
            with self.subTest(url=url):
                self.assert_input_error("INVALID_GITHUB_URL", validation.validate_github_repository_url, url)

    def test_dns_resolution_rejects_private_reserved_and_mixed_addresses(self) -> None:
        def record(address):
            return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))

        with patch.object(socket, "getaddrinfo", return_value=[record("93.184.216.34")]):
            self.assertEqual(validation._resolve_public_addresses("github.com"), ["93.184.216.34"])
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1"):
            family = socket.AF_INET6 if ":" in address else socket.AF_INET
            rec = (
                family,
                socket.SOCK_STREAM,
                6,
                "",
                (address, 443, 0, 0) if family == socket.AF_INET6 else (address, 443),
            )
            with self.subTest(address=address), patch.object(socket, "getaddrinfo", return_value=[rec]):
                self.assert_input_error("GITHUB_URL_FORBIDDEN", validation._resolve_public_addresses, "github.com")
        with patch.object(socket, "getaddrinfo", return_value=[record("93.184.216.34"), record("127.0.0.1")]):
            self.assert_input_error("GITHUB_URL_FORBIDDEN", validation._resolve_public_addresses, "github.com")

    def test_https_connection_uses_pinned_ip_and_hostname_tls(self) -> None:
        class FakeSocket:
            def settimeout(self, timeout):
                self.timeout = timeout

            def close(self):
                self.closed = True

        class FakeContext:
            verify_mode = ssl.CERT_REQUIRED
            check_hostname = True

            def wrap_socket(self, raw, server_hostname):
                self.server_hostname = server_hostname
                self.raw = raw
                return wrapped

        raw = FakeSocket()
        wrapped = FakeSocket()
        context = FakeContext()
        with (
            patch.object(socket, "create_connection", return_value=raw) as create,
            patch.object(validation.ssl, "create_default_context", return_value=context),
        ):
            connection = validation._PinnedHTTPSConnection("api.github.com", "93.184.216.34")
            connection.connect()
        create.assert_called_once_with(("93.184.216.34", 443), timeout=5.0)
        self.assertEqual(context.server_hostname, "api.github.com")
        self.assertIs(connection.sock, wrapped)

    def test_safe_get_passes_the_resolved_ip_to_the_pinned_connection(self) -> None:
        class Response:
            status = 200

            def __init__(self):
                self.read_once = False

            def getheaders(self):
                return [("Content-Length", "3")]

            def read(self, size):
                if self.read_once:
                    return b""
                self.read_once = True
                return b"zip"

        class FakeConnection:
            def __init__(self, host, address):
                calls.append((host, address))
                self.response = Response()

            def putrequest(self, *args, **kwargs):
                pass

            def putheader(self, *args, **kwargs):
                pass

            def endheaders(self):
                pass

            def getresponse(self):
                return self.response

            def close(self):
                pass

        calls = []
        with (
            patch.object(validation, "_resolve_public_addresses", return_value=["93.184.216.34"]),
            patch.object(validation, "_PinnedHTTPSConnection", FakeConnection),
        ):
            status, _headers, body = validation._safe_https_get(
                "https://api.github.com/repos/example/demo", {"api.github.com"}, 10
            )
        self.assertEqual(status, 200)
        self.assertEqual(body, b"zip")
        self.assertEqual(calls, [("api.github.com", "93.184.216.34")])

    def test_https_target_and_redirects_are_allowlisted_and_bounded(self) -> None:
        for url in (
            "http://api.github.com/data",
            "https://127.0.0.1/data",
            "https://api.github.com:443/data",
            "https://user@api.github.com/data",
            "https://api.github.com/line\nbreak",
        ):
            with self.subTest(url=repr(url)):
                self.assert_input_error(
                    "GITHUB_URL_FORBIDDEN", validation._validate_https_target, url, {"api.github.com"}
                )

        with patch.object(
            validation,
            "_safe_https_get",
            side_effect=[(302, {"location": "https://evil.example/private"}, b"")],
        ) as fetch:
            self.assert_input_error(
                "GITHUB_URL_FORBIDDEN",
                validation._get_following_redirects,
                "https://api.github.com/repos/example/demo",
                {"api.github.com"},
                100,
            )
            self.assertEqual(fetch.call_count, 1)

        with patch.object(
            validation,
            "_safe_https_get",
            return_value=(302, {"location": "/next"}, b""),
        ):
            self.assert_input_error(
                "GITHUB_REDIRECT_LIMIT",
                validation._get_following_redirects,
                "https://api.github.com/start",
                {"api.github.com"},
                100,
                max_redirects=1,
            )

    def test_download_github_snapshot_encodes_default_branch_and_uses_only_codeload(self) -> None:
        archive = b"fake zip bytes"
        calls = []

        def fake_fetch(url, allowed_hosts, max_bytes, max_redirects=3):
            calls.append((url, allowed_hosts, max_bytes))
            if "api.github.com" in url:
                return 200, {}, json.dumps({"default_branch": "release/été"}).encode()
            return 200, {}, archive

        with patch.object(validation, "_get_following_redirects", side_effect=fake_fetch):
            result = validation.download_github_snapshot("https://github.com/example/project")
        self.assertEqual(result, archive)
        self.assertEqual(calls[0][0], "https://api.github.com/repos/example/project")
        self.assertIn("release/%C3%A9t%C3%A9", calls[1][0])
        self.assertEqual(calls[1][1], {"codeload.github.com", "codeload.githubusercontent.com"})

    def test_github_metadata_errors_and_bad_default_branch_are_controlled(self) -> None:
        with patch.object(validation, "_get_following_redirects", return_value=(404, {}, b"{}")):
            error = self.assert_input_error(
                "GITHUB_REPOSITORY_UNAVAILABLE",
                validation.download_github_snapshot,
                "https://github.com/example/private",
            )
            self.assertEqual(error.status, 404)
        deep_json = b"[" * 2_000 + b"0" + b"]" * 2_000
        for metadata in (b"invalid json", b"{}", b'{"default_branch":"../main"}', deep_json):
            with (
                self.subTest(metadata=metadata),
                patch.object(validation, "_get_following_redirects", return_value=(200, {}, metadata)),
            ):
                self.assert_input_error(
                    "GITHUB_INVALID_RESPONSE",
                    validation.download_github_snapshot,
                    "https://github.com/example/repo",
                )

    def test_network_fetch_bounds_declared_and_actual_response_size(self) -> None:
        class Response:
            status = 200

            def getheaders(self):
                return [("Content-Length", "11")]

        class FakeConnection:
            def __init__(self, *_args):
                pass

            def putrequest(self, *_args, **_kwargs):
                pass

            def putheader(self, *_args, **_kwargs):
                pass

            def endheaders(self):
                pass

            def getresponse(self):
                return Response()

            def close(self):
                pass

        with (
            patch.object(validation, "_resolve_public_addresses", return_value=["93.184.216.34"]),
            patch.object(validation, "_PinnedHTTPSConnection", FakeConnection),
        ):
            self.assert_input_error(
                "ARCHIVE_TOO_LARGE",
                validation._safe_https_get,
                "https://codeload.github.com/example/repo/archive.zip",
                {"codeload.github.com"},
                10,
            )


if __name__ == "__main__":
    unittest.main()
