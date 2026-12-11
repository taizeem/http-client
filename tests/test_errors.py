from __future__ import annotations

import errno
import socket
from collections.abc import Callable

import pytest

from http_client import transport
from http_client.cli import main
from http_client.client import fetch
from http_client.errors import (
    ConnectionFailedError,
    ConnectionLostError,
    DNSResolutionError,
    HTTPClientError,
    IncompleteResponseError,
    InvalidRequestError,
    InvalidURLError,
    MalformedResponseError,
    NetworkError,
    RequestTimeoutError,
    ResponseError,
    TLSError,
    UnsupportedEncodingError,
)
from http_client.transport import fetch_raw

ServeBytes = Callable[..., int]

ALL_ERRORS = [
    InvalidURLError,
    InvalidRequestError,
    NetworkError,
    DNSResolutionError,
    ConnectionFailedError,
    RequestTimeoutError,
    ConnectionLostError,
    TLSError,
    ResponseError,
    MalformedResponseError,
    IncompleteResponseError,
    UnsupportedEncodingError,
]


def unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(port: int):
    return fetch("GET", f"http://127.0.0.1:{port}/", timeout=2)


# --- the hierarchy ---------------------------------------------------------


@pytest.mark.parametrize("error", ALL_ERRORS)
def test_every_error_derives_from_the_base(error: type[Exception]) -> None:
    assert issubclass(error, HTTPClientError)


def test_errors_are_grouped_by_category() -> None:
    for error in (
        DNSResolutionError,
        ConnectionFailedError,
        RequestTimeoutError,
        ConnectionLostError,
    ):
        assert issubclass(error, NetworkError)
    for error in (MalformedResponseError, IncompleteResponseError, UnsupportedEncodingError):
        assert issubclass(error, ResponseError)
    assert not issubclass(TLSError, NetworkError)


# --- network failures ------------------------------------------------------


def test_dns_failure_names_the_host() -> None:
    with pytest.raises(DNSResolutionError, match="no-such-host.invalid"):
        fetch("GET", "http://no-such-host.invalid/")


def test_connection_refused_is_explained() -> None:
    with pytest.raises(ConnectionFailedError, match="refused"):
        fetch("GET", f"http://127.0.0.1:{unused_port()}/")


def test_connect_timeout_says_how_long(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_connect(self: socket.socket, address: object) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket.socket, "connect", fake_connect)
    with pytest.raises(ConnectionFailedError, match="timed out after 0.5 seconds"):
        fetch("GET", "http://127.0.0.1:9/", timeout=0.5)


def test_silent_server_gives_read_timeout(serve_bytes: ServeBytes) -> None:
    port = serve_bytes(b"", hang=True)
    with pytest.raises(RequestTimeoutError, match="0.3 seconds"):
        fetch("GET", f"http://127.0.0.1:{port}/", timeout=0.3)


def test_unexpected_oserror_is_wrapped(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = socket.socketpair()

    def boom(sock: socket.socket, recv_size: int = 4096) -> bytes:
        raise OSError(errno.EHOSTUNREACH, "No route to host")

    monkeypatch.setattr(transport, "open_connection", lambda host, port, timeout: a)
    monkeypatch.setattr(transport, "receive_until_close", boom)
    with b, pytest.raises(ConnectionLostError, match="No route to host"):
        fetch_raw("example.test", 80, b"GET / HTTP/1.1\r\n\r\n")


# --- bad input -------------------------------------------------------------


def test_invalid_url_is_reported() -> None:
    with pytest.raises(InvalidURLError):
        fetch("GET", "ftp://example.com/")


@pytest.mark.parametrize("value", ["ok\r\nInjected: yes", "café"])
def test_bad_header_value_is_an_invalid_request(value: str) -> None:
    with pytest.raises(InvalidRequestError, match="invalid request"):
        fetch("GET", "http://127.0.0.1:9/", headers={"X-Test": value})


# --- bad responses ---------------------------------------------------------


def test_garbage_status_line_is_malformed(serve_bytes: ServeBytes) -> None:
    with pytest.raises(MalformedResponseError, match="HTTP version"):
        get(serve_bytes(b"this is not http\r\n\r\n"))


def test_empty_response_is_incomplete(serve_bytes: ServeBytes) -> None:
    with pytest.raises(IncompleteResponseError, match="empty"):
        get(serve_bytes(b""))


def test_truncated_headers_are_incomplete(serve_bytes: ServeBytes) -> None:
    with pytest.raises(IncompleteResponseError, match="headers"):
        get(serve_bytes(b"HTTP/1.1 200 OK\r\nContent-Le"))


def test_truncated_body_is_incomplete(serve_bytes: ServeBytes) -> None:
    response = b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nshort"
    with pytest.raises(IncompleteResponseError, match="expected 100"):
        get(serve_bytes(response))


def test_invalid_content_length_is_malformed(serve_bytes: ServeBytes) -> None:
    response = b"HTTP/1.1 200 OK\r\nContent-Length: abc\r\n\r\nhello"
    with pytest.raises(MalformedResponseError, match="Content-Length"):
        get(serve_bytes(response))


def test_unsupported_transfer_encoding(serve_bytes: ServeBytes) -> None:
    response = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: gzip\r\n\r\nx"
    with pytest.raises(UnsupportedEncodingError, match="gzip"):
        get(serve_bytes(response))


# --- the command line ------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["GET", "ftp://example.com/"],
        ["GET", "http://no-such-host.invalid/"],
        ["GET", "http://127.0.0.1:9/", "-H", "X-Name: café"],
    ],
)
def test_cli_reports_errors_on_one_line(argv: list[str], capsys) -> None:
    assert main(argv) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")
    assert captured.err.count("\n") == 1  # one line, no traceback


def test_ctrl_c_exits_with_130(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    def interrupted(*args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("http_client.cli.fetch", interrupted)
    assert main(["GET", "http://example.com/"]) == 130