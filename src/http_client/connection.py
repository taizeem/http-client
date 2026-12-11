"""TCP connection setup: DNS resolution, connecting, and TLS."""

from __future__ import annotations

import socket
import ssl

from http_client.errors import ConnectionFailedError, DNSResolutionError, TLSError

# One entry returned by socket.getaddrinfo():
# (address family, socket type, protocol, canonical name, socket address)
AddrInfo = tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple]


def resolve(host: str, port: int) -> list[AddrInfo]:
    """Resolve a hostname to a list of candidate addresses."""
    try:
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise DNSResolutionError(f"cannot resolve host {host!r}: {exc}") from exc


def _explain(error: OSError | None, timeout: float) -> str:
    """Turn a connect failure into a message that says what to check."""
    if error is None:
        return "no usable address"
    if isinstance(error, TimeoutError):
        return f"timed out after {timeout:g} seconds"
    if isinstance(error, ConnectionRefusedError):
        return "connection refused (is a server listening on that port?)"
    return str(error)


def open_connection(host: str, port: int, timeout: float = 10.0) -> socket.socket:
    """Resolve ``host`` and return a connected TCP socket.

    The caller owns the returned socket and must close it.
    """
    last_error: OSError | None = None

    for family, socktype, proto, _canonname, sockaddr in resolve(host, port):
        sock: socket.socket | None = None
        try:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(timeout)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            if sock is not None:
                sock.close()

    raise ConnectionFailedError(
        f"could not connect to {host}:{port}: {_explain(last_error, timeout)}"
    ) from last_error


def make_context() -> ssl.SSLContext:
    """A client TLS context with certificate and hostname verification on."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def wrap_tls(
    sock: socket.socket, host: str, context: ssl.SSLContext | None = None
) -> ssl.SSLSocket:
    """Run the TLS handshake over a connected socket and verify the server.

    ``host`` is used for SNI and for matching the certificate's names.
    On failure the underlying socket is closed.
    """
    context = context or make_context()
    try:
        return context.wrap_socket(sock, server_hostname=host)
    except ssl.SSLCertVerificationError as exc:
        sock.close()
        raise TLSError(
            f"certificate verification failed for {host}: {exc.verify_message}"
        ) from exc
    except ssl.SSLError as exc:
        sock.close()
        raise TLSError(f"TLS handshake with {host} failed: {exc}") from exc
    except TimeoutError:
        sock.close()
        raise  # fetch_raw reports this as RequestTimeoutError
    except OSError as exc:
        sock.close()
        raise TLSError(f"TLS handshake with {host} failed: {exc}") from exc