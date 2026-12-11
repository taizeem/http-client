"""Tests against the real internet. Opt in with: uv run pytest -m network"""

from __future__ import annotations

import pytest

from http_client.client import fetch
from http_client.errors import HTTPClientError

pytestmark = pytest.mark.network


def test_public_http() -> None:
    response = fetch("GET", "http://example.com/")
    assert response.status == 200
    assert b"Example Domain" in response.body


def test_public_https() -> None:
    response = fetch("GET", "https://example.com/")
    assert response.status == 200
    assert b"Example Domain" in response.body


@pytest.mark.parametrize(
    "subdomain", ["expired", "wrong.host", "self-signed", "untrusted-root"]
)
def test_bad_certificates_are_refused(subdomain: str) -> None:
    # Whatever the network does (certificate error, reset, timeout), the
    # client must never return a response from a site with a bad certificate.
    with pytest.raises(HTTPClientError):
        fetch("GET", f"https://{subdomain}.badssl.com/", timeout=5)