from __future__ import annotations

import socket
import threading
from collections.abc import Callable, Iterator

import pytest


@pytest.fixture
def serve_bytes() -> Iterator[Callable[..., int]]:
    """Factory: start a one-shot server that replies with fixed bytes.

    The server reads the request headers, then sends ``response`` and closes.
    With ``hang=True`` it reads the request and then stays silent instead.
    Calling the factory returns the server's port.
    """
    servers: list[socket.socket] = []
    threads: list[threading.Thread] = []
    release = threading.Event()

    def start(response: bytes, *, hang: bool = False) -> int:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen()

        def run() -> None:
            conn, _ = srv.accept()
            with conn:
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(4096)
                    if not chunk:
                        return
                    data += chunk
                if hang:
                    release.wait(5)
                    return
                conn.sendall(response)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        servers.append(srv)
        threads.append(thread)
        return srv.getsockname()[1]

    yield start
    release.set()
    for srv in servers:
        srv.close()
    for thread in threads:
        thread.join(timeout=3)