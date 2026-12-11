"""Every exception this package raises on purpose, in one place."""

from __future__ import annotations


class HTTPClientError(Exception):
    """Base class: catching this catches every expected failure."""


class InvalidURLError(HTTPClientError):
    """The URL cannot be used to make a request."""


class InvalidRequestError(HTTPClientError):
    """The method, headers, or body cannot be serialized safely."""


class NetworkError(HTTPClientError):
    """Moving bytes to or from the server failed."""


class DNSResolutionError(NetworkError):
    """The hostname could not be turned into an IP address."""


class ConnectionFailedError(NetworkError):
    """A TCP connection could not be established to any address."""


class RequestTimeoutError(NetworkError):
    """The server did not respond within the timeout."""


class ConnectionLostError(NetworkError):
    """The connection was reset or broken while sending or receiving."""


class TLSError(HTTPClientError):
    """The TLS handshake or a certificate check failed."""


class ResponseError(HTTPClientError):
    """The server's reply could not be used."""


class MalformedResponseError(ResponseError):
    """The response violates the HTTP/1.1 message format."""


class IncompleteResponseError(ResponseError):
    """The response ended before the message was complete."""


class UnsupportedEncodingError(ResponseError):
    """The response uses a transfer encoding we do not implement."""