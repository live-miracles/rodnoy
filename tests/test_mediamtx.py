from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import override

import pytest

from rodnoy.mediamtx import MediaMtx, MediaMtxError


class _Api(BaseHTTPRequestHandler):
    answer = (200, b"{}")

    def do_GET(self) -> None:
        status, body = self.answer
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    @override
    def log_message(self, format: str, *args: object) -> None:
        pass


class _MediaMtx(MediaMtx):
    """Only asks, at an address where a stand-in answers."""

    def __init__(self, address: str) -> None:
        self._api_address = address


@pytest.fixture
def mediamtx() -> Iterator[MediaMtx]:
    server = HTTPServer(("127.0.0.1", 0), _Api)
    Thread(target=server.serve_forever, daemon=True).start()
    yield _MediaMtx(f"127.0.0.1:{server.server_port}")
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize(
    ("status", "body", "published"),
    [
        (200, b'{"online": true}', True),
        (200, b'{"online": false}', False),
        (404, b'{"error": "path not found"}', False),
    ],
)
def test_mediamtx_says_whether_a_source_is_sent(
    mediamtx: MediaMtx, monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, published: bool
) -> None:
    monkeypatch.setattr(_Api, "answer", (status, body))

    assert mediamtx.is_published("source") is published


def test_no_answer_is_not_taken_for_a_live_source(
    mediamtx: MediaMtx, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Api, "answer", (500, b""))

    with pytest.raises(MediaMtxError, match="500"):
        mediamtx.is_published("source")
