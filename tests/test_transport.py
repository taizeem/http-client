from __future__ import annotations

import socket
import struct
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest

from http_client.transport import (
    ConnectionLostError,
    RequestTimeoutError,
    fetch_raw,
    receive_until_close,
)

REQUEST = b"GET / HTTP/1.1\r\nHost: test\r\nConnection: close\r\n\r\n"


@contextmanager
def serve(handler: Callable[[socket.socket], None]) -> Iterator[int]:
    """Run a one-connection TCP server in a thread; yield its port."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen()

    def run() -> None:
        conn, _ = srv.accept()
        with conn:
            handler(conn)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        yield srv.getsockname()[1]
    finally:
        srv.close()
        thread.join(timeout=3)


def test_receive_until_close_joins_chunks() -> None:
    a, b = socket.socketpair()
    with a, b:
        a.sendall(b"hello, world")
        a.close()
        # recv_size=3 forces many recv() calls
        assert receive_until_close(b, recv_size=3) == b"hello, world"


def test_receive_until_close_empty_stream() -> None:
    a, b = socket.socketpair()
    with a, b:
        a.close()
        assert receive_until_close(b) == b""


def test_fetch_raw_sends_exact_bytes_and_returns_response() -> None:
    received: list[bytes] = []

    def handler(conn: socket.socket) -> None:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(1024)
            if not chunk:
                break
            data += chunk
        received.append(data)
        conn.sendall(b"HTTP/1.1 200 OK\r\n\r\nhi")

    with serve(handler) as port:
        response = fetch_raw("127.0.0.1", port, REQUEST)

    assert received == [REQUEST]
    assert response == b"HTTP/1.1 200 OK\r\n\r\nhi"


def test_response_arriving_in_pieces() -> None:
    pieces = [b"HTTP/1.1 200 OK\r\n", b"Content-Length: 5\r\n\r\n", b"he", b"llo"]

    def handler(conn: socket.socket) -> None:
        conn.recv(1024)
        for piece in pieces:
            conn.sendall(piece)
            time.sleep(0.05)  # let each piece travel separately

    with serve(handler) as port:
        assert fetch_raw("127.0.0.1", port, REQUEST) == b"".join(pieces)


def test_large_response_is_fully_received() -> None:
    payload = bytes(range(256)) * 4096  # 1 MiB of varied bytes

    def handler(conn: socket.socket) -> None:
        conn.recv(1024)
        conn.sendall(payload)

    with serve(handler) as port:
        assert fetch_raw("127.0.0.1", port, REQUEST) == payload


def test_empty_response() -> None:
    def handler(conn: socket.socket) -> None:
        conn.recv(1024)  # read the request, then close without replying

    with serve(handler) as port:
        assert fetch_raw("127.0.0.1", port, REQUEST) == b""


def test_silent_server_times_out() -> None:
    release = threading.Event()

    with serve(lambda conn: release.wait(5)) as port:
        try:
            with pytest.raises(RequestTimeoutError):
                fetch_raw("127.0.0.1", port, REQUEST, timeout=0.3)
        finally:
            release.set()


def test_connection_reset_is_reported() -> None:
    def handler(conn: socket.socket) -> None:
        # SO_LINGER with on=1, timeout=0 makes close() send RST, not FIN.
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))

    with serve(handler) as port:
        with pytest.raises(ConnectionLostError):
            fetch_raw("127.0.0.1", port, REQUEST)