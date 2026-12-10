from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest

from http_client import connection
from http_client.connection import (
    ConnectionFailedError,
    DNSResolutionError,
    open_connection,
    resolve,
)


@pytest.fixture
def server() -> Iterator[socket.socket]:
    """A real listening TCP server on a free local port."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))  # port 0 = let the OS pick a free port
    srv.listen()
    yield srv
    srv.close()


def unused_port() -> int:
    """Return a local port that nothing is listening on."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_resolve_ip_literal() -> None:
    results = resolve("127.0.0.1", 8080)
    assert results[0][4] == ("127.0.0.1", 8080)


def test_resolve_localhost_returns_addresses() -> None:
    assert len(resolve("localhost", 80)) >= 1


def test_resolve_unknown_host_raises() -> None:
    # ".invalid" is reserved by RFC 2606 and never resolves.
    with pytest.raises(DNSResolutionError):
        resolve("no-such-host.invalid", 80)


def test_open_connection_succeeds(server: socket.socket) -> None:
    port = server.getsockname()[1]
    with open_connection("127.0.0.1", port) as sock:
        assert sock.getpeername() == ("127.0.0.1", port)
        assert sock.gettimeout() == 10.0


def test_connection_refused_raises() -> None:
    with pytest.raises(ConnectionFailedError):
        open_connection("127.0.0.1", unused_port())


def test_timeout_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_connect(self: socket.socket, address: object) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket.socket, "connect", fake_connect)
    with pytest.raises(ConnectionFailedError, match="timed out"):
        open_connection("127.0.0.1", 9, timeout=0.1)


def test_falls_back_to_next_address(
    server: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    dead = ("127.0.0.1", unused_port())
    alive = server.getsockname()
    fake_results = [
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", dead),
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", alive),
    ]
    monkeypatch.setattr(connection, "resolve", lambda host, port: fake_results)

    with open_connection("example.test", alive[1]) as sock:
        assert sock.getpeername() == alive