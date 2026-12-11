"""Integration tests: the whole client against a real local HTTP server."""

from __future__ import annotations

import shutil
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from http_client.cli import main
from http_client.client import fetch

LARGE = bytes(range(256)) * 20480  # exactly 5 MiB of varied bytes
CHUNKS = [b"Hello, ", b"chunked ", b"world!"]
NO_BODY = {204, 304}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        pass  # keep test output quiet

    def _reply(
        self, status: int, body: bytes = b"", extra: list[tuple[str, str]] | None = None
    ) -> None:
        self.send_response(status)
        for name, value in extra or []:
            self.send_header(name, value)
        if status not in NO_BODY:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD" and status not in NO_BODY:
            self.wfile.write(body)

    def _chunked(self) -> None:
        self.send_response(200)
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        for piece in CHUNKS:
            self.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
        self.wfile.write(b"0\r\n\r\n")

    def _route(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        request_body = self.rfile.read(length) if length else b""
        if self.path.startswith("/status/"):
            code = int(self.path.rsplit("/", 1)[1])
            self._reply(code, f"status {code}".encode())
        elif self.path == "/empty":
            self._reply(200)
        elif self.path == "/large":
            self._reply(200, LARGE)
        elif self.path == "/chunked":
            self._chunked()
        elif self.path == "/redirect":
            self._reply(302, b"", [("Location", "/empty")])
        elif self.path == "/echo":
            self._reply(200, request_body, [("X-Method", self.command)])
        else:
            self._reply(404, b"not found")

    do_GET = do_HEAD = do_POST = _route


@pytest.fixture(scope="module")
def base_url() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


@pytest.mark.parametrize("code", [200, 201, 204, 301, 304, 400, 404, 500, 503])
def test_status_codes(base_url: str, code: int) -> None:
    response = fetch("GET", f"{base_url}/status/{code}")
    assert response.status == code
    assert response.body == (b"" if code in NO_BODY else f"status {code}".encode())


def test_empty_body(base_url: str) -> None:
    response = fetch("GET", f"{base_url}/empty")
    assert (response.status, response.body) == (200, b"")


def test_large_body_is_byte_exact(base_url: str) -> None:
    response = fetch("GET", f"{base_url}/large")
    assert len(response.body) == len(LARGE)
    assert response.body == LARGE


def test_chunked_body_is_decoded(base_url: str) -> None:
    response = fetch("GET", f"{base_url}/chunked")
    assert response.header("Transfer-Encoding") == "chunked"
    assert response.header("Content-Length") is None
    assert response.body == b"".join(CHUNKS)


def test_head_reports_length_but_has_no_body(base_url: str) -> None:
    response = fetch("HEAD", f"{base_url}/large")
    assert response.header("Content-Length") == str(len(LARGE))
    assert response.body == b""


def test_post_body_round_trip(base_url: str) -> None:
    response = fetch("POST", f"{base_url}/echo", body="héllo".encode("utf-8"))
    assert response.header("X-Method") == "POST"
    assert response.body == "héllo".encode("utf-8")


def test_redirects_are_reported_not_followed(base_url: str) -> None:
    response = fetch("GET", f"{base_url}/redirect")
    assert response.status == 302
    assert response.header("Location") == "/empty"


def test_cli_writes_large_body_unchanged(base_url: str, capsysbinary) -> None:
    assert main(["GET", f"{base_url}/large"]) == 0
    assert capsysbinary.readouterr().out == LARGE


@pytest.mark.skipif(shutil.which("curl") is None, reason="curl is not installed")
@pytest.mark.parametrize("path", ["/large", "/chunked", "/empty"])
def test_body_matches_curl(base_url: str, path: str) -> None:
    url = base_url + path
    curl = subprocess.run(
        ["curl", "-sS", url], capture_output=True, check=True, timeout=30
    )
    assert fetch("GET", url).body == curl.stdout