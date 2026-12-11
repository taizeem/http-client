"""Parse raw HTTP/1.1 response bytes."""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEX_DIGITS = re.compile(rb"[0-9a-fA-F]+")


class MalformedResponseError(Exception):
    """The response violates the HTTP/1.1 message format."""


class IncompleteResponseError(Exception):
    """The response ended before the message was complete."""


class UnsupportedEncodingError(Exception):
    """The response uses a transfer encoding we do not implement."""


@dataclass(frozen=True)
class Response:
    version: str
    status: int
    reason: str
    headers: list[tuple[str, str]]
    body: bytes

    def header_all(self, name: str) -> list[str]:
        """Every value for ``name`` (case-insensitive), in order."""
        wanted = name.lower()
        return [value for key, value in self.headers if key.lower() == wanted]

    def header(self, name: str) -> str | None:
        """The first value for ``name``, or None."""
        values = self.header_all(name)
        return values[0] if values else None


def _parse_status_line(line: str) -> tuple[str, int, str]:
    parts = line.split(" ", 2)
    if len(parts) < 2:
        raise MalformedResponseError(f"bad status line: {line!r}")
    version, code = parts[0], parts[1]
    reason = parts[2] if len(parts) == 3 else ""
    if version not in ("HTTP/1.0", "HTTP/1.1"):
        raise MalformedResponseError(f"unsupported HTTP version: {version!r}")
    if not (len(code) == 3 and code.isascii() and code.isdigit()):
        raise MalformedResponseError(f"bad status code: {code!r}")
    return version, int(code), reason


def _parse_headers(lines: list[str]) -> list[tuple[str, str]]:
    headers: list[tuple[str, str]] = []
    for line in lines:
        if line[:1] in (" ", "\t"):
            raise MalformedResponseError(f"obsolete line folding: {line!r}")
        name, colon, value = line.partition(":")
        if not colon or not name or any(ch in name for ch in " \t"):
            raise MalformedResponseError(f"bad header line: {line!r}")
        headers.append((name, value.strip(" \t")))
    return headers


def _decode_chunked(data: bytes) -> bytes:
    body = bytearray()
    pos = 0
    while True:
        eol = data.find(b"\r\n", pos)
        if eol == -1:
            raise IncompleteResponseError("chunk size line is incomplete")
        size_text = data[pos:eol].split(b";", 1)[0].strip()
        if not _HEX_DIGITS.fullmatch(size_text):
            raise MalformedResponseError(f"bad chunk size: {size_text!r}")
        size = int(size_text, 16)
        pos = eol + 2
        if size == 0:
            break
        end = pos + size
        if len(data) < end + 2:
            raise IncompleteResponseError("chunk data is incomplete")
        if data[end : end + 2] != b"\r\n":
            raise MalformedResponseError("chunk data is not followed by CRLF")
        body += data[pos:end]
        pos = end + 2

    # Skip optional trailer headers until the final blank line.
    while True:
        eol = data.find(b"\r\n", pos)
        if eol == -1:
            raise IncompleteResponseError("missing final CRLF after last chunk")
        if eol == pos:
            return bytes(body)
        pos = eol + 2


def _content_length(headers: list[tuple[str, str]]) -> int | None:
    values = {v for k, v in headers if k.lower() == "content-length"}
    if not values:
        return None
    if len(values) > 1:
        raise MalformedResponseError(f"conflicting Content-Length values: {sorted(values)}")
    (value,) = values
    if not (value.isascii() and value.isdigit()):
        raise MalformedResponseError(f"invalid Content-Length: {value!r}")
    try:
        return int(value)
    except ValueError:  # more digits than int() is willing to convert
        raise MalformedResponseError(
            f"Content-Length has an absurd number of digits ({len(value)})"
        ) from None


def parse_response(raw: bytes, *, head_request: bool = False) -> Response:
    """Parse the complete bytes of one HTTP response.

    Set ``head_request`` when the request was HEAD: such responses never
    have a body, even if they carry a Content-Length header.
    """
    if not raw:
        raise IncompleteResponseError("empty response: the server sent no data")

    head, separator, rest = raw.partition(b"\r\n\r\n")
    if not separator:
        raise IncompleteResponseError("response ended before the end of the headers")

    lines = head.decode("latin-1").split("\r\n")
    version, status, reason = _parse_status_line(lines[0])
    headers = _parse_headers(lines[1:])
    response = Response(version, status, reason, headers, b"")

    if head_request or 100 <= status < 200 or status in (204, 304):
        return Response(version, status, reason, headers, b"")

    codings = response.header_all("transfer-encoding")
    if codings:
        if ", ".join(codings).strip().lower() != "chunked":
            raise UnsupportedEncodingError(f"unsupported Transfer-Encoding: {codings}")
        return Response(version, status, reason, headers, _decode_chunked(rest))

    length = _content_length(headers)
    if length is None:
        body = rest  # no framing information: body runs until the connection closed
    elif len(rest) < length:
        raise IncompleteResponseError(f"body has {len(rest)} bytes, expected {length}")
    else:
        body = rest[:length]
    return Response(version, status, reason, headers, body)