from __future__ import annotations

import socket
import ssl
import struct
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
import trustme

from http_client.cli import main
from http_client.connection import make_context
from http_client.errors import TLSError
from http_client.transport import fetch_raw

REQUEST = b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
RESPONSE = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nhi"


@pytest.fixture(scope="module")
def ca() -> trustme.CA:
    """A throwaway certificate authority, created in memory."""
    return trustme.CA()


def client_context(trusted: trustme.CA) -> ssl.SSLContext:
    """A verifying client context that trusts only ``trusted``."""
    context = ssl.create_default_context()
    trusted.configure_trust(context)
    return context


def server_context(issuer: trustme.CA, *names: str) -> ssl.SSLContext:
    """A server context whose certificate is valid for ``names``."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    issuer.issue_cert(*names).configure_cert(context)
    return context


@contextmanager
def tls_serve(
    context: ssl.SSLContext, handler: Callable[[ssl.SSLSocket], None]
) -> Iterator[int]:
    """Run a one-connection TLS server in a thread; yield its port."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen()

    def run() -> None:
        conn, _ = srv.accept()
        try:
            with context.wrap_socket(conn, server_side=True) as tls_conn:
                handler(tls_conn)
        except OSError:
            pass  # a client that rejects our certificate aborts the handshake

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        yield srv.getsockname()[1]
    finally:
        srv.close()
        thread.join(timeout=3)


def reply(conn: ssl.SSLSocket) -> None:
    """Read one request, send a fixed response."""
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(1024)
        if not chunk:
            break
        data += chunk
    conn.sendall(RESPONSE)


def test_default_context_keeps_verification_on() -> None:
    context = make_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_https_round_trip(ca: trustme.CA) -> None:
    with tls_serve(server_context(ca, "localhost"), reply) as port:
        response = fetch_raw(
            "localhost", port, REQUEST, tls=True, context=client_context(ca)
        )
    assert response == RESPONSE


def test_server_name_indication_is_sent(ca: trustme.CA) -> None:
    seen: list[str | None] = []
    context = server_context(ca, "localhost")
    context.sni_callback = lambda sock, name, ctx: seen.append(name)
    with tls_serve(context, reply) as port:
        fetch_raw("localhost", port, REQUEST, tls=True, context=client_context(ca))
    assert seen == ["localhost"]


def test_certificate_from_untrusted_ca_is_rejected(ca: trustme.CA) -> None:
    stranger = trustme.CA()  # the client will trust this CA, not the real signer
    with tls_serve(server_context(ca, "localhost"), reply) as port:
        with pytest.raises(TLSError, match="certificate"):
            fetch_raw(
                "localhost", port, REQUEST, tls=True, context=client_context(stranger)
            )


def test_hostname_mismatch_is_rejected(ca: trustme.CA) -> None:
    # The certificate is perfectly valid, but for a different name.
    with tls_serve(server_context(ca, "other.example"), reply) as port:
        with pytest.raises(TLSError, match="certificate"):
            fetch_raw(
                "localhost", port, REQUEST, tls=True, context=client_context(ca)
            )


def test_default_context_does_not_trust_unknown_ca(ca: trustme.CA) -> None:
    with tls_serve(server_context(ca, "localhost"), reply) as port:
        with pytest.raises(TLSError):
            fetch_raw("localhost", port, REQUEST, tls=True)


def test_plain_http_server_fails_the_handshake() -> None:
    def plain_server_reply(conn: socket.socket) -> None:
        conn.recv(4096)  # swallow the ClientHello
        conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen()

    def run() -> None:
        conn, _ = srv.accept()
        with conn:
            plain_server_reply(conn)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        with pytest.raises(TLSError):
            fetch_raw("127.0.0.1", srv.getsockname()[1], REQUEST, tls=True)
    finally:
        srv.close()
        thread.join(timeout=3)


def test_reset_during_handshake_is_a_tls_error() -> None:
    def reset_at_once(conn: socket.socket) -> None:
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen()

    def run() -> None:
        conn, _ = srv.accept()
        with conn:
            reset_at_once(conn)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        with pytest.raises(TLSError, match="handshake"):
            fetch_raw("127.0.0.1", srv.getsockname()[1], REQUEST, tls=True)
    finally:
        srv.close()
        thread.join(timeout=3)


def test_cli_reports_certificate_failure(ca: trustme.CA, capsys) -> None:
    with tls_serve(server_context(ca, "localhost"), reply) as port:
        assert main(["GET", f"https://localhost:{port}/"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: certificate verification failed for localhost")