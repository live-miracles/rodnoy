"""Opens the real page in Edge without its window, for test_page.py and scripts/screenshots.py.

Behind the page run the real App, Setup, Updater and PageApi. Only the engine, the downloads and
Ollama are stand-ins, so what the page is shown cannot drift from what rodnoy sends it.
"""

import json
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any, override
from unittest.mock import patch

from playwright.sync_api import Browser, Page, Route

from rodnoy.__main__ import PageApi
from rodnoy.app import App
from rodnoy.dub import Skipped, Spoken, Translated
from rodnoy.listener import Utterance
from rodnoy.settings import Settings, save_settings
from rodnoy.setup import Part, Setup
from rodnoy.update import Updater
from rodnoy.voices import VoiceStore, load_catalogue

WEB = Path(__file__).parents[1] / "src" / "rodnoy" / "web"
# Browsers trust this address like HTTPS; without that the page may not ask for sound devices.
_ADDRESS = "http://localhost/"
# Not left to Windows, whose registry may call JavaScript plain text.
_TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
}
_WAIT_SECONDS = 10

_CATALOGUE = load_catalogue()
_INSTALLED = ("ru_RU-dmitri-medium", "ru_RU-irina-medium", "de_DE-thorsten-high")
_DOWNLOADING = "ru_RU-denis-medium"

_PHRASES = (
    (
        "Good evening, and welcome to everyone who has joined us tonight.",
        "Добрый вечер, и добро пожаловать всем, кто присоединился к нам сегодня.",
        "Guten Abend und willkommen an alle, die heute dabei sind.",
    ),
    (
        "Sadhana is simple. Let the breath find its own rhythm.",
        "Садхана проста. Пусть дыхание найдёт свой ритм.",
        "Sadhana ist einfach. Lassen Sie den Atem seinen Rhythmus finden.",
    ),
    (
        "If a thought comes, let it come. If it goes, let it go.",
        "Если мысль приходит, пусть приходит. Если уходит, пусть уходит.",
        "Kommt ein Gedanke, lassen Sie ihn kommen. Geht er, lassen Sie ihn gehen.",
    ),
)


class FakeEngine:
    """Stands in for the models, the GPU and SRT."""

    def __init__(self) -> None:
        self.live: set[str] = set()
        self.source_live = False
        self.playing = False
        self.start_error = ""
        self.open_error = ""

    def open(self, srt_port: int) -> None:
        if self.open_error:
            raise OSError(self.open_error)

    def start(self, language: str, voice: str, settings: Settings) -> None:
        if self.start_error:
            raise OSError(self.start_error)
        self.live.add(language)

    def stop(self, language: str) -> None:
        self.live.discard(language)

    def source_is_live(self) -> bool:
        return self.source_live or self.playing

    def play_file(self, file: Path) -> None:
        self.playing = True

    def stop_file(self) -> None:
        self.playing = False

    def file_is_playing(self) -> bool:
        return self.playing

    def file_error(self) -> str:
        return ""

    def dub_is_live(self, language: str) -> bool:
        return language in self.live

    def listen_url(self, path: str) -> str:
        return f"{_ADDRESS}listen/{path}"

    def preview_url(self) -> str:
        return f"{_ADDRESS}preview/source"

    def close(self) -> None:
        pass


class _FakeSetup(Setup):
    """Does not look for the Ollama of this PC."""

    ollama_status = "ready"

    @override
    def check_ollama(self) -> None:
        with self._lock:
            self._ollama["status"] = self.ollama_status


class Backend:
    """rodnoy without its window, in a folder of its own."""

    def __init__(self, folder: Path, settings: Settings, *, set_up: bool = True) -> None:
        self.folder = folder
        self.engine = FakeEngine()
        self.downloads_may_finish = Event()
        self.downloads_may_finish.set()
        save_settings(folder / "settings.json", settings)
        voices = VoiceStore(folder / "voices", _CATALOGUE, self._download)
        for key in _INSTALLED:
            voices.download(key, lambda _: None)
        self.setup = _FakeSetup(
            [
                Part("Speech recognition (Whisper)", 1_600_000_000, lambda: set_up, self._install),
                Part("Speech synthesis (Piper)", 90_000_000, lambda: True, self._install),
            ],
            lambda: self.app.ollama(),
            lambda: self.app.open_port(),
        )
        self.setup.check_ollama()
        self.app = App(self.engine, folder, voices, self.setup.is_ready)
        self.updater = Updater(
            "0.1.0",
            (folder / "release.json").as_uri(),
            folder,
            self.app.all_stopped,
            lambda _: None,
        )
        self.api = PageApi(self.app, self.setup, self.updater)

    def _download(
        self, url: str, sha256: str, target: Path, on_progress: Callable[[int], None], /
    ) -> None:
        on_progress(30_000_000)
        # The Voice's small settings file comes first and is there at once.
        if url.endswith(".onnx"):
            self.downloads_may_finish.wait()

    def _install(self, on_progress: Callable[[int], None]) -> None:
        on_progress(700_000_000)
        self.downloads_may_finish.wait()

    def start_dub(self, language: str) -> None:
        self.app.start(language)
        self._wait_until(lambda: self._status(language) in ("running", "stopped"))

    def _status(self, language: str) -> str:
        dubs = self.app.state()["dubs"]
        return next(dub["status"] for dub in dubs if dub["language"] == language)

    def _wait_until(self, holds: Callable[[], bool]) -> None:
        deadline = time.monotonic() + _WAIT_SECONDS
        while not holds():
            if time.monotonic() > deadline:
                raise TimeoutError
            time.sleep(0.01)


def _idle(backend: Backend) -> None:
    """Set up, with every Dub stopped."""


def _empty(backend: Backend) -> None:
    """No Dubs."""
    for language in ("ru", "de", "es"):
        backend.app.remove_dub(language)


def _live(backend: Backend) -> None:
    """Two Dubs translate a Test file."""
    file = backend.folder / "evening-talk.mp4"
    file.touch()
    backend.app.choose_file(file)
    backend.app.play_file()
    for language in ("ru", "de"):
        backend.start_dub(language)
    for number, (text, *translations) in enumerate(_PHRASES, 1):
        utterance = Utterance(number, text, "en", 0.0, 0.5, 0.4)
        backend.app.on_utterance(utterance)
        for language, translation in zip(("ru", "de"), translations, strict=True):
            backend.app.on_dub(language, Translated(utterance, translation, 0.6, 0.2))
            if number == 2 and language == "de":
                backend.app.on_dub(
                    language, Skipped(number, text, "Piper did not speak: timed out")
                )
            elif number < len(_PHRASES):
                backend.app.on_dub(language, Spoken(number, translation, 2.4))


def _setup(backend: Backend) -> None:
    """A new PC, where a part and Ollama's model are missing."""
    backend.setup.ollama_status = "no model"
    backend.setup.check_ollama()


def _trouble(backend: Backend) -> None:
    """A port in use, a Dub that failed, a download under way and an update."""
    backend.engine.open_error = "Port 8890 is in use by another program"
    backend.app.open_port()
    backend.engine.start_error = "Ollama does not answer at http://127.0.0.1:11434"
    backend.start_dub("ru")
    backend.downloads_may_finish.clear()
    backend.app.download_voice(_DOWNLOADING)
    installer = {
        "name": "rodnoy-setup-0.2.0.exe",
        "browser_download_url": "https://example.invalid/setup.exe",
        "size": 40_000_000,
        "digest": "sha256:0",
    }
    release = json.dumps({"tag_name": "v0.2.0", "assets": [installer]})
    (backend.folder / "release.json").write_text(release, encoding="utf-8")
    backend.updater.check()


SCENES: dict[str, Callable[[Backend], None]] = {
    "live": _live,
    "idle": _idle,
    "empty": _empty,
    "setup": _setup,
    "trouble": _trouble,
}


@dataclass
class FakeWindow:
    backend: Backend
    page: Page
    # What the browser reported, such as an uncaught exception.
    errors: list[str] = field(default_factory=list)
    refreshes: int = 0

    def settle(self) -> None:
        """Wait until the page has drawn all that is so now."""
        # The refresh under way may have begun earlier; the third one starts after the second drew.
        wanted, deadline = self.refreshes + 3, time.monotonic() + _WAIT_SECONDS
        while self.refreshes < wanted:
            if time.monotonic() > deadline:
                raise TimeoutError(f"The page does not refresh. Errors: {self.errors}")
            self.page.wait_for_timeout(20)

    def show(self, screen: str) -> None:
        self.page.locator(f'nav [data-screen="{screen}"]').click()

    def _call(self, name: str, values: list[Any]) -> Any:
        if name == "state":
            self.refreshes += 1
        return getattr(self.backend.api, name)(*values)


def actions() -> list[str]:
    """What the page may call: pywebview offers it every public method."""
    with TemporaryDirectory() as folder:
        return _actions(Backend(Path(folder), Settings()).api)


def _actions(api: PageApi) -> list[str]:
    return [name for name in dir(api) if not name.startswith("_") and callable(getattr(api, name))]


@contextmanager
def open_window(
    browser: Browser,
    scene: str,
    *,
    theme: str = "dark",
    size: tuple[int, int] = (1280, 800),
    api_delay_ms: int = 0,
) -> Generator[FakeWindow]:
    """Show a scene. With a delay, the functions of `pywebview.api` arrive after the page."""
    settings = Settings(
        theme=theme,
        dubs={"ru": "ru_RU-dmitri-medium", "de": "de_DE-thorsten-high", "es": ""},
    )
    width, height = size
    with (
        TemporaryDirectory() as folder,
        # Not the address of this PC, which would end up in screenshots.
        patch("rodnoy.app.local_address", lambda: "192.168.1.40"),
        browser.new_context(
            viewport={"width": width, "height": height},
            reduced_motion="reduce",
            # Without this the browser hides the names of the sound devices.
            permissions=["microphone"],
        ) as context,
    ):
        backend = Backend(Path(folder), settings, set_up=scene != "setup")
        backend.app.save_terms(
            [
                {
                    "source": "Sadhana",
                    "variants": ["sadna", "sad hana"],
                    "spellings": {"ru": "Садхана"},
                    "pronunciations": {"ru": "са́дхана"},
                },
                {"source": "Yogi", "variants": [], "spellings": {}, "pronunciations": {}},
            ]
        )
        SCENES[scene](backend)
        page = context.new_page()
        window = FakeWindow(backend, page)
        page.on("pageerror", lambda error: window.errors.append(str(error)))
        page.on(
            "console",
            lambda message: window.errors.append(message.text) if message.type == "error" else None,
        )
        context.route("**/*", _serve)
        context.expose_function("callRodnoy", window._call)
        context.add_init_script(_pywebview(_actions(backend.api), api_delay_ms))
        page.goto(_ADDRESS)
        try:
            yield window
        finally:
            backend.downloads_may_finish.set()


def _serve(route: Route) -> None:
    """Answer with a file of the page; nothing reaches the network."""
    url = route.request.url
    file = WEB / (url.removeprefix(_ADDRESS) or "index.html")
    if url.startswith((f"{_ADDRESS}listen/", f"{_ADDRESS}preview/")):
        # No sound or picture; the page tries again, as while MediaMTX has none yet.
        route.fulfill(status=204)
    elif url.startswith(_ADDRESS) and file.is_file():
        route.fulfill(body=file.read_bytes(), content_type=f"{_TYPES[file.suffix]}; charset=utf-8")
    else:
        route.fulfill(status=404)


def _pywebview(names: list[str], delay_ms: int) -> str:
    """As pywebview does it: `api` first, and its functions later, just before the event."""
    return f"""
        window.pywebview = {{ api: {{}} }};
        const ready = () => {{
          for (const name of {json.dumps(names)})
            window.pywebview.api[name] = (...values) => window.callRodnoy(name, values);
          dispatchEvent(new CustomEvent("pywebviewready"));
        }};
        if ({delay_ms}) setTimeout(ready, {delay_ms});
        else ready();
        // The page's own pauses are a tenth as long, so that nobody has to wait for its refreshes.
        const wait = window.setTimeout;
        window.setTimeout = (action, ms, ...values) => wait(action, ms / 10, ...values);
    """
