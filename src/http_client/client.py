"""Tie the pieces together: URL -> request bytes -> socket -> Response."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from http_client.errors import InvalidRequestError
from http_client.request import build_request
from http_client.response import Response, parse_response
from http_client.transport import fetch_raw
from http_client.url import parse_url


def fetch(
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 10.0,
    on_request: Callable[[bytes], None] | None = None,
) -> Response:
    """Send one HTTP request and return the parsed response.

    ``on_request`` is called with the exact request bytes just before they
    are sent, which lets the CLI show them even if the request then fails.
    """
    target = parse_url(url)
    try:
        request = build_request(
            method,
            target.host,
            target.target,
            port=target.host_header_port,
            headers=headers,
            body=body,
        )
    except ValueError as exc:  # includes UnicodeEncodeError
        raise InvalidRequestError(f"invalid request: {exc}") from exc
    if on_request is not None:
        on_request(request)
    raw = fetch_raw(target.host, target.port, request, timeout, tls=target.tls)
    return parse_response(raw, head_request=method.upper() == "HEAD")