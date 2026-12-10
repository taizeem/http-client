"""TCP connection setup: DNS resolution and connecting a socket."""

from __future__ import annotations

import socket

# One entry returned by socket.getaddrinfo():
# (address family, socket type, protocol, canonical name, socket address)
AddrInfo = tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple]


class DNSResolutionError(Exception):
    """The hostname could not be turned into an IP address."""


class ConnectionFailedError(Exception):
    """A TCP connection could not be established to any address."""


def resolve(host: str, port: int) -> list[AddrInfo]:
    """Resolve a hostname to a list of candidate addresses."""
    try:
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise DNSResolutionError(f"cannot resolve host {host!r}: {exc}") from exc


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

    raise ConnectionFailedError(f"could not connect to {host}:{port}: {last_error}") from last_error