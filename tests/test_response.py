from __future__ import annotations

import pytest

from http_client.response import (
    IncompleteResponseError,
    MalformedResponseError,
    UnsupportedEncodingError,
    parse_response,
)


def raw(head: str, body: bytes = b"") -> bytes:
    """Build response bytes from a head written with plain newlines."""
    return head.replace("\n", "\r\n").encode("latin-1") + b"\r\n\r\n" + body


def test_basic_response() -> None:
    r = parse_response(
        raw("HTTP/1.1 200 OK\nContent-Type: text/plain\nContent-Length: 5", b"hello")
    )
    assert (r.version, r.status, r.reason) == ("HTTP/1.1", 200, "OK")
    assert r.header("Content-Type") == "text/plain"
    assert r.body == b"hello"


def test_status_line_without_reason_phrase() -> None:
    r = parse_response(raw("HTTP/1.1 200"))
    assert r.status == 200
    assert r.reason == ""


def test_header_lookup_is_case_insensitive() -> None:
    r = parse_response(raw("HTTP/1.1 200 OK\nContent-Type: text/html"))
    assert r.header("CONTENT-type") == "text/html"
    assert r.header("X-Missing") is None


def test_duplicate_headers_are_preserved() -> None:
    r = parse_response(raw("HTTP/1.1 200 OK\nSet-Cookie: a=1\nSet-Cookie: b=2"))
    assert r.header_all("set-cookie") == ["a=1", "b=2"]
    assert r.header("set-cookie") == "a=1"


def test_header_value_whitespace_and_colons() -> None:
    r = parse_response(
        raw("HTTP/1.1 301 Moved\nLocation:   http://example.com:80/x  \nX-Pad:\t spaced \t")
    )
    assert r.header("Location") == "http://example.com:80/x"
    assert r.header("X-Pad") == "spaced"


def test_body_may_contain_a_blank_line() -> None:
    body = b"a\r\n\r\nb"
    assert parse_response(raw("HTTP/1.1 200 OK", body)).body == body


def test_content_length_trims_extra_bytes() -> None:
    r = parse_response(raw("HTTP/1.1 200 OK\nContent-Length: 3", b"hello"))
    assert r.body == b"hel"


def test_truncated_body_raises() -> None:
    with pytest.raises(IncompleteResponseError):
        parse_response(raw("HTTP/1.1 200 OK\nContent-Length: 10", b"short"))


def test_zero_content_length() -> None:
    assert parse_response(raw("HTTP/1.1 200 OK\nContent-Length: 0")).body == b""


def test_no_framing_reads_until_close() -> None:
    assert parse_response(raw("HTTP/1.1 200 OK", b"until close")).body == b"until close"


def test_chunked_body() -> None:
    body = b"5\r\nHello\r\n7\r\n, world\r\n0\r\n\r\n"
    r = parse_response(raw("HTTP/1.1 200 OK\nTransfer-Encoding: chunked", body))
    assert r.body == b"Hello, world"


def test_chunked_extensions_and_uppercase_hex() -> None:
    body = b"A;ext=1\r\n0123456789\r\n0\r\n\r\n"
    r = parse_response(raw("HTTP/1.1 200 OK\nTransfer-Encoding: chunked", body))
    assert r.body == b"0123456789"


def test_chunked_trailers_are_ignored() -> None:
    body = b"3\r\nabc\r\n0\r\nX-Trailer: v\r\n\r\n"
    r = parse_response(raw("HTTP/1.1 200 OK\nTransfer-Encoding: chunked", body))
    assert r.body == b"abc"


def test_chunked_wins_over_content_length() -> None:
    body = b"3\r\nabc\r\n0\r\n\r\n"
    head = "HTTP/1.1 200 OK\nTransfer-Encoding: chunked\nContent-Length: 999"
    assert parse_response(raw(head, body)).body == b"abc"


@pytest.mark.parametrize(
    "body",
    [
        b"3\r\nabc\r\n",  # no terminating zero-size chunk
        b"5\r\nab",  # chunk data cut short
        b"3\r\nabc\r\n0\r\n",  # missing the final blank line
    ],
)
def test_truncated_chunked_body_raises(body: bytes) -> None:
    with pytest.raises(IncompleteResponseError):
        parse_response(raw("HTTP/1.1 200 OK\nTransfer-Encoding: chunked", body))


@pytest.mark.parametrize(
    "body",
    [
        b"zz\r\nhi\r\n0\r\n\r\n",  # not hex
        b"\r\n0\r\n\r\n",  # empty size
        b"+2\r\nhi\r\n0\r\n\r\n",  # int() would accept this; we must not
    ],
)
def test_bad_chunk_size_raises(body: bytes) -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(raw("HTTP/1.1 200 OK\nTransfer-Encoding: chunked", body))


def test_chunk_not_followed_by_crlf_raises() -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(
            raw("HTTP/1.1 200 OK\nTransfer-Encoding: chunked", b"2\r\nhiXX0\r\n\r\n")
        )


@pytest.mark.parametrize("coding", ["gzip", "gzip, chunked"])
def test_unsupported_transfer_encoding_raises(coding: str) -> None:
    with pytest.raises(UnsupportedEncodingError):
        parse_response(raw(f"HTTP/1.1 200 OK\nTransfer-Encoding: {coding}", b"x"))


def test_head_response_has_no_body() -> None:
    r = parse_response(raw("HTTP/1.1 200 OK\nContent-Length: 5000"), head_request=True)
    assert r.body == b""
    assert r.header("Content-Length") == "5000"


@pytest.mark.parametrize("status_line", ["HTTP/1.1 204 No Content", "HTTP/1.1 304 Not Modified"])
def test_statuses_without_body(status_line: str) -> None:
    r = parse_response(raw(f"{status_line}\nContent-Length: 5", b"extra"))
    assert r.body == b""


def test_empty_input_raises() -> None:
    with pytest.raises(IncompleteResponseError, match="empty"):
        parse_response(b"")


def test_missing_blank_line_raises() -> None:
    with pytest.raises(IncompleteResponseError):
        parse_response(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n")


@pytest.mark.parametrize(
    "status_line",
    ["garbage", "HTTP/1.1 abc OK", "HTTP/1.1 99 Low", "HTTP/2 200 OK"],
)
def test_bad_status_line_raises(status_line: str) -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(raw(status_line))


@pytest.mark.parametrize("value", ["abc", "-5", "+5", "5.0", ""])
def test_invalid_content_length_raises(value: str) -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(raw(f"HTTP/1.1 200 OK\nContent-Length: {value}", b"hello"))


def test_conflicting_content_lengths_raise() -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(raw("HTTP/1.1 200 OK\nContent-Length: 5\nContent-Length: 6", b"hello"))


def test_header_line_without_colon_raises() -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(raw("HTTP/1.1 200 OK\nBroken header line"))


def test_obsolete_line_folding_raises() -> None:
    with pytest.raises(MalformedResponseError):
        parse_response(raw("HTTP/1.1 200 OK\nX-A: 1\n folded"))


def test_binary_body_is_preserved() -> None:
    body = bytes(range(256))
    assert parse_response(raw("HTTP/1.1 200 OK\nContent-Length: 256", body)).body == body

def test_absurdly_long_content_length_raises() -> None:
    # int() refuses digit strings longer than 4300 characters (ValueError).
    head = "HTTP/1.1 200 OK\nContent-Length: " + "9" * 5000
    with pytest.raises(MalformedResponseError):
        parse_response(raw(head, b"hello"))