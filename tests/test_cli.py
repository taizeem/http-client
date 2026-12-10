from __future__ import annotations

import re
import socket
import threading
from collections.abc import Callable, Iterator

import pytest

from http_client.cli import main

RESPONSE = b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"

ServeResponse = Callable[[bytes], tuple[int, list[bytes]]]


@pytest.fixture
def serve_response() -> Iterator[ServeResponse]:
    """Factory: start a server that records one request and sends a fixed reply."""
    sockets: list[socket.socket] = []
    threads: list[threading.Thread] = []

    def start(response: bytes) -> tuple[int, list[bytes]]:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        received: list[bytes] = []

        def run() -> None:
            conn, _ = srv.accept()
            with conn:
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                head, _, body = data.partition(b"\r\n\r\n")
                match = re.search(rb"(?im)^content-length:\s*(\d+)", head)
                wanted = int(match.group(1)) if match else 0
                while len(body) < wanted:  # read the whole body before replying
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    body += chunk
                received.append(head + b"\r\n\r\n" + body)
                conn.sendall(response)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        sockets.append(srv)
        threads.append(thread)
        return srv.getsockname()[1], received

    yield start
    for srv in sockets:
        srv.close()
    for thread in threads:
        thread.join(timeout=3)


def unused_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_get_prints_body(serve_response: ServeResponse, capsysbinary) -> None:
    port, received = serve_response(RESPONSE)
    assert main(["GET", f"http://127.0.0.1:{port}/hi"]) == 0
    assert capsysbinary.readouterr().out == b"hello"
    assert received[0].startswith(b"GET /hi HTTP/1.1\r\n")
    assert f"Host: 127.0.0.1:{port}".encode() in received[0]


def test_lowercase_method_is_accepted(serve_response: ServeResponse, capsysbinary) -> None:
    port, received = serve_response(RESPONSE)
    assert main(["get", f"http://127.0.0.1:{port}/"]) == 0
    assert received[0].startswith(b"GET / HTTP/1.1")


def test_query_string_is_sent(serve_response: ServeResponse, capsysbinary) -> None:
    port, received = serve_response(RESPONSE)
    assert main(["GET", f"http://127.0.0.1:{port}/s?q=1"]) == 0
    assert received[0].startswith(b"GET /s?q=1 HTTP/1.1\r\n")


def test_include_prints_status_and_headers(
    serve_response: ServeResponse, capsysbinary
) -> None:
    port, _ = serve_response(RESPONSE)
    assert main(["-i", "GET", f"http://127.0.0.1:{port}/"]) == 0
    assert capsysbinary.readouterr().out == (
        b"HTTP/1.1 200 OK\nContent-Length: 5\n\nhello"
    )


def test_head_prints_headers_only(serve_response: ServeResponse, capsysbinary) -> None:
    port, _ = serve_response(b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n")
    assert main(["HEAD", f"http://127.0.0.1:{port}/"]) == 0
    assert capsysbinary.readouterr().out == b"HTTP/1.1 200 OK\nContent-Length: 5000\n\n"


def test_post_sends_body_and_content_type(
    serve_response: ServeResponse, capsysbinary
) -> None:
    port, received = serve_response(RESPONSE)
    assert main(["POST", f"http://127.0.0.1:{port}/form", "-d", "name=ada"]) == 0
    assert b"Content-Length: 8\r\n" in received[0]
    assert b"Content-Type: application/x-www-form-urlencoded" in received[0]
    assert received[0].endswith(b"\r\n\r\nname=ada")


def test_custom_header_is_sent(serve_response: ServeResponse, capsysbinary) -> None:
    port, received = serve_response(RESPONSE)
    assert main(["GET", f"http://127.0.0.1:{port}/", "-H", "X-Token: abc"]) == 0
    assert b"X-Token: abc\r\n" in received[0]


def test_explicit_content_type_is_kept(
    serve_response: ServeResponse, capsysbinary
) -> None:
    port, received = serve_response(RESPONSE)
    argv = ["POST", f"http://127.0.0.1:{port}/", "-d", "{}",
            "-H", "Content-Type: application/json"]
    assert main(argv) == 0
    assert b"Content-Type: application/json" in received[0]
    assert b"x-www-form-urlencoded" not in received[0]


def test_verbose_goes_to_stderr(serve_response: ServeResponse, capsysbinary) -> None:
    port, _ = serve_response(RESPONSE)
    assert main(["-v", "GET", f"http://127.0.0.1:{port}/"]) == 0
    captured = capsysbinary.readouterr()
    assert captured.out == b"hello"  # stdout stays clean
    assert b"> GET / HTTP/1.1" in captured.err
    assert b"< HTTP/1.1 200 OK" in captured.err
    assert b"< Content-Length: 5" in captured.err


def test_error_status_still_exits_zero(
    serve_response: ServeResponse, capsysbinary
) -> None:
    port, _ = serve_response(b"HTTP/1.1 404 Not Found\r\nContent-Length: 4\r\n\r\nnope")
    assert main(["GET", f"http://127.0.0.1:{port}/missing"]) == 0
    assert capsysbinary.readouterr().out == b"nope"


def test_connection_refused_gives_exit_code_1(capsysbinary) -> None:
    assert main(["GET", f"http://127.0.0.1:{unused_port()}/"]) == 1
    assert capsysbinary.readouterr().err.startswith(b"error:")


def test_invalid_url_gives_exit_code_1(capsysbinary) -> None:
    assert main(["GET", "ftp://example.com/"]) == 1
    assert b"error:" in capsysbinary.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["GET"],                                    # missing URL
        ["PUT", "http://example.com/"],             # unsupported method
        ["GET", "http://example.com/", "-H", "nocolon"],
        ["GET", "http://example.com/", "-t", "0"],  # timeout must be positive
    ],
)
def test_bad_usage_exits_with_code_2(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(argv)
    assert info.value.code == 2