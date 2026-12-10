"""Serialize an HTTP/1.1 request into the bytes sent over a socket."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

SUPPORTED_METHODS = frozenset({"GET", "HEAD", "POST"})
USER_AGENT = "http-client/0.1"


def _reject_line_breaks(label: str, text: str) -> None:
    """Refuse text containing CR or LF (prevents header injection)."""
    if "\r" in text or "\n" in text:
        raise ValueError(f"{label} must not contain line breaks: {text!r}")


def build_request(
    method: str,
    host: str,
    path: str = "/",
    *,
    port: int | None = None,
    query: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
    body: bytes | None = None,
) -> bytes:
    """Build the raw bytes of an HTTP/1.1 request.

    Pass ``port`` only when it is not the default for the scheme, so
    that it appears in the Host header.
    """
    method = method.upper()
    if method not in SUPPORTED_METHODS:
        raise ValueError(f"unsupported method: {method!r}")

    if not path.startswith("/"):
        path = "/" + path
    if query:
        separator = "&" if "?" in path else "?"
        path += separator + urlencode(query)
    _reject_line_breaks("path", path)
    if " " in path:
        raise ValueError(f"path must not contain spaces: {path!r}")

    host_value = f"[{host}]" if ":" in host and not host.startswith("[") else host
    if port is not None:
        host_value += f":{port}"

    merged: dict[str, str] = {
        "Host": host_value,
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Connection": "close",
    }
    for name, value in (headers or {}).items():
        if not name or any(ch in name for ch in " \t\r\n:"):
            raise ValueError(f"invalid header name: {name!r}")
        _reject_line_breaks(f"header {name!r}", value)
        for existing in [key for key in merged if key.lower() == name.lower()]:
            del merged[existing]
        merged[name] = value

    for existing in [key for key in merged if key.lower() == "content-length"]:
        del merged[existing]
    if body is not None or method == "POST":
        merged["Content-Length"] = str(len(body or b""))

    lines = [f"{method} {path} HTTP/1.1"]
    lines += [f"{name}: {value}" for name, value in merged.items()]
    head = "\r\n".join(lines) + "\r\n\r\n"

    return head.encode("ascii") + (body or b"")