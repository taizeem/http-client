from __future__ import annotations

import pytest

from http_client.errors import InvalidURLError
from http_client.url import ParsedURL, parse_url


def test_http_defaults() -> None:
    parsed = parse_url("http://example.com")
    assert parsed == ParsedURL("http", "example.com", 80, "/")
    assert parsed.tls is False


def test_https_defaults() -> None:
    parsed = parse_url("https://example.com/")
    assert (parsed.port, parsed.tls) == (443, True)


def test_host_header_port() -> None:
    assert parse_url("http://example.com:8080/").host_header_port == 8080
    assert parse_url("http://example.com/").host_header_port is None
    assert parse_url("http://example.com:80/").host_header_port is None
    assert parse_url("https://example.com:80/").host_header_port == 80


def test_path_and_query_preserved() -> None:
    assert parse_url("http://example.com/a/b?x=1&y=2").target == "/a/b?x=1&y=2"


def test_fragment_is_dropped() -> None:
    assert parse_url("http://example.com/a#top").target == "/a"


def test_empty_path_with_query() -> None:
    assert parse_url("http://example.com?x=1").target == "/?x=1"


def test_ipv6_literal() -> None:
    parsed = parse_url("http://[::1]:8000/")
    assert (parsed.host, parsed.port) == ("::1", 8000)


def test_scheme_and_host_are_lowercased() -> None:
    parsed = parse_url("HTTP://Example.COM/")
    assert (parsed.scheme, parsed.host) == ("http", "example.com")


def test_non_ascii_path_is_percent_encoded_but_escapes_are_kept() -> None:
    assert parse_url("http://example.com/café?q=é").target == "/caf%C3%A9?q=%C3%A9"
    assert parse_url("http://example.com/a%20b").target == "/a%20b"


def test_internationalized_host_uses_punycode() -> None:
    assert parse_url("http://bücher.example/").host == "xn--bcher-kva.example"


@pytest.mark.parametrize(
    "url",
    [
        "example.com",                      # no scheme
        "ftp://example.com/",               # unsupported scheme
        "http://",                          # no host
        "http://example.com:abc/",          # port is not a number
        "http://example.com:99999/",        # port out of range
        "http://user:pw@example.com/",      # credentials
        "http://example.com/a b",           # space in URL
        "http://exa mple.com/",             # space in host
        "http://a..b/",                     # empty DNS label
    ],
)
def test_invalid_urls_are_rejected(url: str) -> None:
    with pytest.raises(InvalidURLError):
        parse_url(url)