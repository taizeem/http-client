import http_client


def test_package_imports() -> None:
    assert http_client.__name__ == "http_client"