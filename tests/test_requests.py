from __future__ import annotations

import pytest

from http_client.request import build_request


def split(raw: bytes) -> tuple[list[str], bytes]:
    """Split raw request bytes into (head lines, body)."""
    head, separator, body = raw.partition(b"\r\n\r\n")
    assert separator, "request has no blank line after the headers"
    return head.decode("ascii").split("\r\n"), body


def test_simple_get_exact_bytes() -> None:
    assert build_request("GET", "example.com") == (
        b"GET / HTTP/1.1\r\n"
        b"Host: example.com\r\n"
        b"User-Agent: http-client/0.1\r\n"
        b"Accept: */*\r\n"
        b"Connection: close\r\n"
        b"\r\n"
    )


def test_method_is_normalized_to_uppercase() -> None:
    lines, _ = split(build_request("get", "example.com"))
    assert lines[0] == "GET / HTTP/1.1"


def test_head_request_line() -> None:
    lines, body = split(build_request("HEAD", "example.com", "/x"))
    assert lines[0] == "HEAD /x HTTP/1.1"
    assert body == b""


def test_get_without_body_has_no_content_length() -> None:
    lines, _ = split(build_request("GET", "example.com"))
    assert not any(line.lower().startswith("content-length") for line in lines)


def test_post_with_body() -> None:
    body = b"name=ada"
    lines, sent_body = split(build_request("POST", "example.com", "/form", body=body))
    assert "Content-Length: 8" in lines
    assert sent_body == body


def test_content_length_counts_bytes_not_characters() -> None:
    body = "héllo".encode("utf-8")  # 5 characters, 6 bytes
    lines, _ = split(build_request("POST", "example.com", body=body))
    assert "Content-Length: 6" in lines


def test_post_without_body_sends_zero_length() -> None:
    lines, body = split(build_request("POST", "example.com"))
    assert "Content-Length: 0" in lines
    assert body == b""


def test_user_supplied_content_length_is_replaced() -> None:
    raw = build_request(
        "POST", "example.com", body=b"abc", headers={"content-length": "999"}
    )
    lines, _ = split(raw)
    lengths = [line for line in lines if line.lower().startswith("content-length")]
    assert lengths == ["Content-Length: 3"]


def test_query_parameters_are_encoded() -> None:
    lines, _ = split(
        build_request("GET", "example.com", "/s", query={"q": "a b", "x": "1&2"})
    )
    assert lines[0] == "GET /s?q=a+b&x=1%262 HTTP/1.1"


def test_query_is_appended_to_existing_query_string() -> None:
    lines, _ = split(build_request("GET", "example.com", "/s?a=1", query={"b": "2"}))
    assert lines[0] == "GET /s?a=1&b=2 HTTP/1.1"


def test_path_without_leading_slash_is_fixed() -> None:
    lines, _ = split(build_request("GET", "example.com", "index.html"))
    assert lines[0] == "GET /index.html HTTP/1.1"


def test_port_appears_in_host_header() -> None:
    lines, _ = split(build_request("GET", "localhost", port=8000))
    assert "Host: localhost:8000" in lines


def test_ipv6_host_is_bracketed() -> None:
    lines, _ = split(build_request("GET", "::1", port=8000))
    assert "Host: [::1]:8000" in lines


def test_custom_header_overrides_default_case_insensitively() -> None:
    lines, _ = split(
        build_request("GET", "example.com", headers={"user-agent": "mine/1.0"})
    )
    assert "user-agent: mine/1.0" in lines
    assert "User-Agent: http-client/0.1" not in lines


def test_custom_header_is_added() -> None:
    lines, _ = split(
        build_request("GET", "example.com", headers={"X-Token": "abc"})
    )
    assert "X-Token: abc" in lines


def test_headers_end_with_blank_line() -> None:
    assert build_request("GET", "example.com").endswith(b"\r\n\r\n")


def test_unsupported_method_raises() -> None:
    with pytest.raises(ValueError, match="unsupported method"):
        build_request("DELETE", "example.com")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"headers": {"X-Evil": "ok\r\nInjected: yes"}},
        {"headers": {"Bad\r\nName": "v"}},
        {"headers": {"Bad Name": "v"}},
        {"path": "/a\r\nInjected: yes"},
        {"path": "/has space"},
    ],
)
def test_injection_and_malformed_input_rejected(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        build_request("GET", "example.com", **kwargs)


def test_non_ascii_path_rejected() -> None:
    with pytest.raises(ValueError):
        build_request("GET", "example.com", "/café")