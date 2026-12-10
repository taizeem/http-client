"""Split a URL into the pieces the HTTP client needs."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlsplit

DEFAULT_PORTS = {"http": 80, "https": 443}

# Characters left as-is when percent-encoding. "%" is included so existing
# escapes such as %20 are not encoded a second time.
_PATH_SAFE = "/:@!$&'()*+,;=%"
_QUERY_SAFE = _PATH_SAFE + "?"


class InvalidURLError(ValueError):
    """The URL cannot be used to make a request."""


@dataclass(frozen=True)
class ParsedURL:
    scheme: str
    host: str
    port: int
    target: str  # path plus optional "?query": what goes on the request line

    @property
    def tls(self) -> bool:
        return self.scheme == "https"

    @property
    def host_header_port(self) -> int | None:
        """Port to show in the Host header, or None if it is the default."""
        return None if self.port == DEFAULT_PORTS[self.scheme] else self.port


def parse_url(url: str) -> ParsedURL:
    """Parse an http:// or https:// URL, raising InvalidURLError if unusable."""
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise InvalidURLError(
            f"URL must not contain whitespace or control characters: {url!r}"
        )
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise InvalidURLError(f"invalid URL {url!r}: {exc}") from exc

    scheme = parts.scheme
    if scheme not in DEFAULT_PORTS:
        raise InvalidURLError(f"URL must start with http:// or https://: {url!r}")
    if "@" in parts.netloc:
        raise InvalidURLError(
            "credentials in URLs are not supported; use -H 'Authorization: ...'"
        )

    host = parts.hostname
    if not host:
        raise InvalidURLError(f"URL has no host: {url!r}")
    if ":" not in host:  # an IPv6 literal is not a DNS name
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise InvalidURLError(f"invalid host name {host!r}: {exc}") from exc

    if port is None:
        port = DEFAULT_PORTS[scheme]

    target = quote(parts.path or "/", safe=_PATH_SAFE)
    if parts.query:
        target += "?" + quote(parts.query, safe=_QUERY_SAFE)
    return ParsedURL(scheme, host, port, target)