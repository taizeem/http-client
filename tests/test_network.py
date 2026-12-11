"""Tests against the real internet. Opt in with: uv run pytest -m network"""

from __future__ import annotations

import pytest

from http_client.client import fetch
from http_client.errors import TLSError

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
    with pytest.raises(TLSError):
        fetch("GET", f"https://{subdomain}.badssl.com/")