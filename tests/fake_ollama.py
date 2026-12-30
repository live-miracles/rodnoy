"""Stands in for Ollama's chat, for the tests of the Translator and the Engine."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any, override


class FakeOllama:
    """Answers /api/chat with the next of its replies and keeps what it was asked."""

    def __init__(self) -> None:
        self.replies: list[str] = []
        # Sent instead of a reply.
        self.body: bytes | None = None
        self.status = 200
        self.breaks_after: int | None = None
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers["Content-Length"])
                fake.requests.append(json.loads(self.rfile.read(size)))
                content = fake.replies.pop(0) if fake.replies else ""
                reply = {"message": {"role": "assistant", "content": content}}
                body = fake.body or json.dumps(reply).encode()
                failed = fake.breaks_after is not None and len(fake.requests) > fake.breaks_after
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[: len(body) // 2] if failed else body)

            @override
            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
