# http-client

A command-line HTTP/1.1 client built from scratch on raw TCP sockets, as a
learning project in networking and systems programming. It does not use
`requests`, `urllib` (for sending), or any other HTTP library.

## Features

- GET, HEAD and POST
- HTTP and HTTPS (TLS via `ssl`, with certificate and hostname verification)
- Custom headers, request bodies, query strings in the URL
- Response parsing: status line, headers, `Content-Length`, chunked encoding,
  read-until-close
- Per-operation timeout, verbose mode, curl-like output
- Strict input handling: header injection, bad `Content-Length`, malformed and
  truncated responses are all rejected with one-line errors

## Installation

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/).

    git clone https://github.com/taizeem/http-client
    cd http-client
    uv sync

## Usage

    uv run python -m http_client [options] METHOD URL

| Option | Meaning |
|---|---|
| `-H 'Name: value'` | add a request header (repeatable) |
| `-d TEXT` | request body, sent as UTF-8 |
| `-t SECONDS` | timeout per operation (default 10) |
| `-i` | print status line and headers before the body |
| `-v` | show request and response headers on stderr |

The body goes to stdout and diagnostics to stderr, so redirecting output
saves only the body.

### Examples

    uv run python -m http_client GET https://example.com
    uv run python -m http_client -i GET http://localhost:8000/
    uv run python -m http_client HEAD https://example.com
    uv run python -m http_client -d 'name=ada' POST https://example.com/form
    uv run python -m http_client -H 'Accept: text/html' -t 5 -v GET https://example.com
    uv run python -m http_client GET https://example.com/image.png > image.png

### Exit codes

| Code | Meaning |
|---|---|
| 0 | A valid HTTP response was received (any status code) |
| 1 | The request failed: bad URL, network, TLS, or malformed response |
| 2 | Invalid command-line usage |
| 130 | Interrupted with Ctrl-C |

## Architecture

    cli.py          argparse, output formatting, exit codes
      |
    client.py       fetch(): URL -> Response
      |-- url.py        parse_url(): scheme, host, port, request target
      |-- request.py    build_request(): fields -> request bytes
      |-- transport.py  fetch_raw(): send bytes, read bytes until close
      |     |-- connection.py  DNS resolution, TCP connect, TLS wrapping
      +-- response.py   parse_response(): bytes -> Response
    errors.py       every exception, under one base class (HTTPClientError)

Each layer has one job. Only `connection.py` and `transport.py` touch sockets,
and only `response.py` interprets response bytes, so every module can be tested
alone. The data flow for one request:

    URL -> parse_url -> build_request -> open_connection -> (wrap_tls)
        -> sendall -> recv until close -> parse_response -> Response

## Development

    uv run pytest                 # unit and local integration tests
    uv run pytest -m network      # also needs internet (public sites)

## Known limitations

- **No connection reuse.** Every request sends `Connection: close`.
- **No redirects.** A 301/302 is returned as-is, never followed.
- **Timeouts are per operation**, not a total deadline. A server sending one
  byte every few seconds can keep a request alive indefinitely.
- **Connect timeout applies per address**, so a host with several dead
  addresses can take several times the timeout.
- **No response size limit.** The whole response is held in memory.
- **Truncation is only detectable with framing.** A body with neither
  `Content-Length` nor chunked encoding that is cut short looks like a normal end.
- **Only `chunked` is supported** as a transfer encoding. Content encodings
  such as gzip are not sent or decoded.
- **1xx responses** (such as `100 Continue`) are not handled specially.
- **Repeated `-H` for the same name** keeps only the last value.
- Only GET, HEAD and POST. No proxies, cookies, authentication helpers,
  HTTP/2, or HTTP/3.
- Credentials in URLs are rejected on purpose; pass `-H 'Authorization: ...'`.