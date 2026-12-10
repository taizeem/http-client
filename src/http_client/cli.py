"""Command-line interface: ``python -m http_client METHOD URL``."""

from __future__ import annotations

import argparse
import sys

from http_client.client import fetch
from http_client.connection import ConnectionFailedError, DNSResolutionError, TLSError
from http_client.response import (
    IncompleteResponseError,
    MalformedResponseError,
    Response,
    UnsupportedEncodingError,
)
from http_client.transport import ConnectionLostError, RequestTimeoutError

# Failures we expect and report as one-line messages. ValueError covers bad
# URLs and rejected headers. Phase 9 will refine this list.
EXPECTED_ERRORS = (
    ValueError,
    DNSResolutionError,
    ConnectionFailedError,
    ConnectionLostError,
    RequestTimeoutError,
    TLSError,
    MalformedResponseError,
    IncompleteResponseError,
    UnsupportedEncodingError,
)


def _header(text: str) -> tuple[str, str]:
    """argparse type for -H: split 'Name: value' into a pair."""
    name, colon, value = text.partition(":")
    if not colon or not name.strip():
        raise argparse.ArgumentTypeError(
            f"header must look like 'Name: value', got {text!r}"
        )
    return name.strip(), value.strip()


def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError("timeout must be greater than 0")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="http_client",
        description="A minimal HTTP client built on raw TCP sockets.",
    )
    parser.add_argument(
        "method", type=str.upper, choices=["GET", "HEAD", "POST"],
        help="HTTP method (case-insensitive)",
    )
    parser.add_argument("url", help="http:// or https:// URL")
    parser.add_argument(
        "-H", "--header", dest="headers", action="append", type=_header,
        default=[], metavar="'NAME: VALUE'", help="add a request header (repeatable)",
    )
    parser.add_argument("-d", "--data", help="request body, sent as UTF-8")
    parser.add_argument(
        "-t", "--timeout", type=_positive_float, default=10.0, metavar="SECONDS",
        help="per-operation timeout (default: 10)",
    )
    parser.add_argument(
        "-i", "--include", action="store_true",
        help="print the status line and headers before the body",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="show the request and response headers on stderr",
    )
    return parser


def _status_line(response: Response) -> str:
    return f"{response.version} {response.status} {response.reason}".rstrip()


def _head_lines(response: Response) -> list[str]:
    return [_status_line(response)] + [f"{n}: {v}" for n, v in response.headers]


def _show_request(request: bytes) -> None:
    head = request.partition(b"\r\n\r\n")[0].decode("ascii")
    for line in head.split("\r\n"):
        print(f"> {line}", file=sys.stderr)
    print(">", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    headers = dict(args.headers)
    body = args.data.encode("utf-8") if args.data is not None else None
    if body is not None and not any(n.lower() == "content-type" for n in headers):
        headers["Content-Type"] = "application/x-www-form-urlencoded"

    try:
        response = fetch(
            args.method,
            args.url,
            headers=headers,
            body=body,
            timeout=args.timeout,
            on_request=_show_request if args.verbose else None,
        )
    except EXPECTED_ERRORS as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.verbose:
        for line in _head_lines(response):
            print(f"< {line}", file=sys.stderr)
        print("<", file=sys.stderr)

    out = sys.stdout.buffer
    if args.include or args.method == "HEAD":
        out.write(("\n".join(_head_lines(response)) + "\n\n").encode("latin-1"))
    out.write(response.body)
    out.flush()
    return 0