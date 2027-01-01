"""Entry point: opens the app window."""

import logging
import os
import subprocess
import sys
from collections.abc import Callable
from importlib import import_module
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.parse import urlsplit

import webview

from rodnoy import __version__, paths, single_instance
from rodnoy.app import App
from rodnoy.download import download
from rodnoy.engine import Engine, Programs
from rodnoy.parts import all_parts
from rodnoy.setup import Setup
from rodnoy.update import LATEST_RELEASE, Updater
from rodnoy.voices import VoiceStore, load_catalogue

_PAGE = Path(__file__).parent / "web" / "index.html"
_ICON = Path(__file__).parent / "rodnoy.ico"
_CLOSE_SECONDS = 10
_CSV_FILES = "CSV file (*.csv)"
_MEDIA_FILES = (
    "Sound or video (*.wav;*.mp3;*.m4a;*.aac;*.flac;*.ogg;*.opus;*.mp4;*.mkv;*.mov;*.webm;*.ts)"
)


class PageApi:
    """What the page may call: these actions of the App and nothing else."""

    def __init__(self, app: App, setup: Setup, updater: Updater) -> None:
        self.download_update = updater.download
        self.install_update = updater.install
        self.check_ollama = setup.check_ollama
        self.pull_model = setup.pull_model
        self.start = app.start
        self.stop = app.stop
        self.play_file = app.play_file
        self.stop_file = app.stop_file
        self.add_dub = app.add_dub
        self.remove_dub = app.remove_dub
        self.save_settings = app.save_settings
        self.voices = app.voices
        self.choose_voice = app.choose_voice
        self.download_voice = app.download_voice
        self.uninstall_voice = app.uninstall_voice
        self.term_list = app.term_list
        self.save_terms = app.save_terms
        self.add_variant = app.add_variant
        self.choose_theme = app.choose_theme
        self.choose_headphones = app.choose_headphones
        self.set_ducking = app.set_ducking
        self.set_volume = app.set_volume
        self._app = app
        self._setup = setup
        self._updater = updater

    def state(self) -> dict[str, Any]:
        return {
            **self._app.state(),
            "setup": self._setup.state(),
            "update": self._updater.state(),
        }

    def install(self) -> None:
        """Download everything that is missing on this PC."""
        self._setup.install()
        self._app.download_missing_voices()

    def choose_file(self) -> None:
        """Ask for a file to play as the Source."""
        chosen = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN, file_types=(_MEDIA_FILES, "All files (*.*)")
        )
        if chosen is not None:
            self._app.choose_file(Path(chosen[0]))

    def import_terms(self) -> None:
        """Ask for a CSV file and add its terms."""
        chosen = webview.windows[0].create_file_dialog(
            webview.FileDialog.OPEN, file_types=(_CSV_FILES,)
        )
        if chosen is None:
            return
        try:
            text = Path(chosen[0]).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ValueError("Save the file as “CSV UTF-8” in Excel and import it again") from None
        self._app.import_terms(text)

    def export_terms(self) -> None:
        """Ask where to save the Term list as a CSV file."""
        chosen = webview.windows[0].create_file_dialog(
            webview.FileDialog.SAVE, save_filename="term-list.csv", file_types=(_CSV_FILES,)
        )
        if chosen is not None:
            file = Path(chosen if isinstance(chosen, str) else chosen[0])
            # With a byte order mark, without which Excel garbles Cyrillic.
            file.write_text(self._app.export_terms(), encoding="utf-8-sig", newline="")


def main() -> None:
    if not single_instance.claim():
        return
    _log_to(paths.HOME / "rodnoy.log")
    _claim_taskbar_button()
    engine = Engine(
        Programs(),
        lambda: app.terms,
        lambda utterance: app.on_utterance(utterance),
        lambda language, event: app.on_dub(language, event),
        lambda message: app.on_failure(message),
    )
    setup = Setup(all_parts(), lambda: app.ollama(), lambda: app.open_port())
    voices = VoiceStore(paths.VOICES, load_catalogue(), download)
    app = App(engine, paths.HOME, voices, setup.is_ready)
    Thread(target=setup.check_ollama, daemon=True).start()
    updater = Updater(__version__, LATEST_RELEASE, paths.UPDATES, app.all_stopped, _run_installer)
    if "RODNOY_UV" in os.environ:
        # Only when installed: the launcher sets this, and a repository updates with git.
        Thread(target=updater.check, daemon=True).start()
    # The first: without it the window cannot reach MediaMTX on this same PC over WebRTC. The
    # second: without it the Source's levels stay still until the window is clicked.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
        "--allow-loopback-in-peer-connection --autoplay-policy=no-user-gesture-required"
    )
    window = webview.create_window(
        f"rodnoy {__version__}",
        str(_PAGE),
        js_api=PageApi(app, setup, updater),
        width=1280,
        height=800,
        min_size=(760, 480),
        background_color=_background(app.theme()),
    )
    assert window
    window.events.loaded += lambda: _allow_device_names(window)
    if "RODNOY_DEV" in os.environ:
        Thread(target=_reload_on_change, daemon=True).start()
    webview.start(icon=str(_ICON))
    _finish(app.close)


def _claim_taskbar_button() -> None:
    """Without this the taskbar files the window under Python, and shows Python's icon."""
    if sys.platform == "win32":
        import ctypes

        # The installer gives its shortcut the same ID.
        ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID("rodnoy")


def _allow_device_names(window: webview.Window) -> None:
    """Let the page see the names of the sound devices, to choose headphones among them.

    Browsers tie these to the permission for the microphone, which rodnoy never opens.
    """
    if sys.platform != "win32":
        return
    try:
        # .NET, which has no types for the checker; pywebview has loaded it.
        core = import_module("Microsoft.Web.WebView2.Core")
        system = import_module("System")
        form: Any = window.native
        page = urlsplit(window.get_current_url() or "")

        def allow() -> None:
            form.browser.webview.CoreWebView2.Profile.SetPermissionStateAsync(
                core.CoreWebView2PermissionKind.Microphone,
                f"{page.scheme}://{page.netloc}",
                core.CoreWebView2PermissionState.Allow,
            )

        form.Invoke(system.Action(allow))
    except Exception:
        # Dubs do not need it; only listening does.
        logging.getLogger(__name__).exception("The names of the sound devices are not available")


def _reload_on_change() -> None:
    """In development: load the page again when one of its files is saved."""
    # A development dependency, which installed copies do not have.
    from watchfiles import watch

    for _ in watch(_PAGE.parent):
        for window in webview.windows:
            window.run_js("location.reload()")


def _background(theme: str) -> str:
    """The page's background colour, shown while the page loads."""
    return "#f7f7f8" if theme == "light" else "#0e0e10"


def _run_installer(installer: Path) -> None:
    """Start the installer and close; it waits for that and then opens the new version."""
    subprocess.Popen([installer, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/UPDATE=yes"])
    webview.windows[0].destroy()


def _finish(close: Callable[[], None]) -> None:
    """Stop the Dubs, but do not keep a closed window's program around if that hangs."""
    closing = Thread(target=close, daemon=True)
    closing.start()
    closing.join(_CLOSE_SECONDS)


def _log_to(file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(file, maxBytes=5_000_000, backupCount=2, encoding="utf-8")
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[handler]
    )


if __name__ == "__main__":
    main()
