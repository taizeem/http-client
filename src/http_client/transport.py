"""Send raw request bytes over TCP and read the raw response bytes."""

from __future__ import annotations

import socket

from http_client.connection import open_connection

RECV_SIZE = 4096


class RequestTimeoutError(Exception):
    """The server did not respond within the timeout."""


class ConnectionLostError(Exception):
    """The connection was reset or broken while sending or receiving."""


def receive_until_close(sock: socket.socket, recv_size: int = RECV_SIZE) -> bytes:
    """Read from ``sock`` until the peer closes the connection."""
    chunks: list[bytes] = []
    while True:
        chunk = sock.recv(recv_size)
        if not chunk:  # b"" means the peer closed: end of stream
            break
        chunks.append(chunk)
    return b"".join(chunks)


def fetch_raw(host: str, port: int, request: bytes, timeout: float = 10.0) -> bytes:
    """Connect, send ``request``, and return everything the server sends back."""
    try:
        with open_connection(host, port, timeout) as sock:
            sock.sendall(request)
            return receive_until_close(sock)
    except TimeoutError as exc:
        raise RequestTimeoutError(
            f"no response from {host}:{port} within {timeout} seconds"
        ) from exc
    except (ConnectionResetError, BrokenPipeError) as exc:
        raise ConnectionLostError(f"connection to {host}:{port} was lost: {exc}") from exc