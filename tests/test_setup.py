import json
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any, override

import pytest

from rodnoy.download import DownloadError
from rodnoy.setup import Part, Setup


class FakePart:
    """A part whose download is under the test's control."""

    def __init__(self, ready: bool = False) -> None:
        self.ready = ready
        self.installs = 0
        self.fails = False
        self.may_finish = Event()
        self.may_finish.set()

    def is_ready(self) -> bool:
        return self.ready

    def install(self, on_progress: Callable[[int], None]) -> None:
        self.installs += 1
        on_progress(40)
        self.may_finish.wait(5)
        if self.fails:
            raise DownloadError("the download broke off")
        self.ready = True


class FakeOllama:
    """Has no model until one is pulled."""

    def __init__(self) -> None:
        self.models: list[str] = []
        # Sent instead of the models.
        self.tags: dict[str, Any] | None = None
        self.pull_lines: list[dict[str, object]] = [
            {"status": "pulling", "digest": "a", "total": 100, "completed": 60},
            {"status": "success"},
        ]
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                tags = {"models": [{"name": name} for name in fake.models]}
                self._answer([tags if fake.tags is None else fake.tags])

            def do_POST(self) -> None:
                size = int(self.headers["Content-Length"])
                model = json.loads(self.rfile.read(size))["model"]
                if fake.pull_lines[-1].get("status") == "success":
                    fake.models.append(model)
                self._answer(fake.pull_lines)

            def _answer(self, lines: list[dict[str, Any]]) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write("\n".join(map(json.dumps, lines)).encode())

            @override
            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


@pytest.fixture
def ollama() -> Iterator[FakeOllama]:
    fake = FakeOllama()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def make_setup(
    parts: dict[str, FakePart],
    url: str = "http://127.0.0.1:9",
    on_ready: Callable[[], None] = lambda: None,
) -> Setup:
    return Setup(
        [Part(name, 100, part.is_ready, part.install) for name, part in parts.items()],
        lambda: (url, "qwen3:8b"),
        on_ready,
    )


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def shown(setup: Setup, name: str) -> dict[str, Any]:
    return next(part for part in setup.state()["parts"] if part["name"] == name)


def test_a_pc_that_has_everything_downloads_nothing() -> None:
    parts = {"Whisper": FakePart(ready=True), "ffmpeg": FakePart(ready=True)}
    setup = make_setup(parts)

    assert setup.is_ready()
    setup.install()

    assert [part.installs for part in parts.values()] == [0, 0]


def test_only_the_missing_part_is_downloaded() -> None:
    parts = {"Whisper": FakePart(), "ffmpeg": FakePart(ready=True)}
    setup = make_setup(parts)
    assert not setup.is_ready()

    setup.install()
    wait_until(setup.is_ready)

    assert [part.installs for part in parts.values()] == [1, 0]


def test_each_part_shows_its_progress() -> None:
    whisper = FakePart()
    whisper.may_finish.clear()
    setup = make_setup({"Whisper": whisper})

    setup.install()
    wait_until(lambda: shown(setup, "Whisper")["received"] == 40)

    assert shown(setup, "Whisper")["status"] == "installing"
    assert shown(setup, "Whisper")["size"] == 100
    whisper.may_finish.set()


def test_a_failed_part_says_why_and_only_it_is_tried_again() -> None:
    parts = {"Whisper": FakePart(), "ffmpeg": FakePart()}
    parts["Whisper"].fails = True
    setup = make_setup(parts)
    setup.install()
    wait_until(lambda: shown(setup, "Whisper")["error"] == "the download broke off")
    wait_until(lambda: shown(setup, "ffmpeg")["status"] == "ready")

    parts["Whisper"].fails = False
    setup.install()
    wait_until(setup.is_ready)

    assert [part.installs for part in parts.values()] == [2, 1]


def test_the_app_is_told_once_when_everything_is_there() -> None:
    told: list[bool] = []
    parts = {"Whisper": FakePart(), "ffmpeg": FakePart()}
    setup = make_setup(parts, on_ready=lambda: told.append(True))

    setup.install()
    wait_until(setup.is_ready)

    wait_until(lambda: told == [True])


def test_an_ollama_that_is_not_running_is_shown() -> None:
    setup = make_setup({})

    setup.check_ollama()

    assert setup.state()["ollama"]["status"] == "unreachable"


def test_a_missing_model_is_pulled(ollama: FakeOllama) -> None:
    setup = make_setup({}, ollama.url)
    setup.check_ollama()
    assert setup.state()["ollama"]["status"] == "no model"

    setup.pull_model()

    wait_until(lambda: setup.state()["ollama"]["status"] == "ready")
    assert ollama.models == ["qwen3:8b"]


def test_a_pull_that_fails_says_why(ollama: FakeOllama) -> None:
    ollama.pull_lines = [{"error": "no such model"}]
    setup = make_setup({}, ollama.url)

    setup.pull_model()

    wait_until(lambda: setup.state()["ollama"]["error"] == "no such model")
    assert setup.state()["ollama"]["status"] == "no model"


def test_a_mistyped_port_is_shown_as_unreachable() -> None:
    setup = make_setup({}, "http://127.0.0.1:abc")

    setup.check_ollama()

    assert setup.state()["ollama"]["status"] == "unreachable"


@pytest.mark.parametrize("tags", [{}, {"models": None}, {"models": [{}]}])
def test_an_answer_that_is_not_ollamas_is_shown_as_unreachable(
    ollama: FakeOllama, tags: dict[str, Any]
) -> None:
    ollama.tags = tags
    setup = make_setup({}, ollama.url)

    setup.check_ollama()

    assert setup.state()["ollama"]["status"] == "unreachable"


def test_a_garbled_pull_can_be_tried_again(ollama: FakeOllama) -> None:
    ollama.pull_lines = [{"digest": "a", "total": 100, "completed": None}]
    setup = make_setup({}, ollama.url)

    setup.pull_model()

    wait_until(lambda: setup.state()["ollama"]["error"] != "")
    assert setup.state()["ollama"]["status"] == "no model"


def test_a_pull_that_stops_early_says_so(ollama: FakeOllama) -> None:
    ollama.pull_lines = [{"status": "pulling", "digest": "a", "total": 100, "completed": 60}]
    setup = make_setup({}, ollama.url)

    setup.pull_model()

    wait_until(lambda: setup.state()["ollama"]["error"] == "The download broke off")
