"""Entry point: opens the app window."""

import logging
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Thread

import webview

from rodnoy import __version__, paths
from rodnoy.app import App
from rodnoy.download import download
from rodnoy.engine import Engine
from rodnoy.voices import VoiceStore, load_catalogue

_PAGE = Path(__file__).parent / "web" / "index.html"
_CLOSE_SECONDS = 10
_CSV_FILES = "CSV file (*.csv)"


class PageApi:
    """What the page may call: these actions of the App and nothing else."""

    def __init__(self, app: App) -> None:
        self.state = app.state
        self.start = app.start
        self.stop = app.stop
        self.add_dub = app.add_dub
        self.remove_dub = app.remove_dub
        self.save_settings = app.save_settings
        self.voices = app.voices
        self.choose_voice = app.choose_voice
        self.download_voice = app.download_voice
        self.term_list = app.term_list
        self.save_terms = app.save_terms
        self.add_variant = app.add_variant
        self._app = app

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
    _log_to(paths.HOME / "rodnoy.log")
    engine = Engine(
        lambda: app.terms,
        lambda utterance: app.on_utterance(utterance),
        lambda language, event: app.on_dub(language, event),
    )
    app = App(engine, paths.HOME, VoiceStore(paths.VOICES, load_catalogue(), download))
    webview.create_window(
        f"rodnoy {__version__}",
        str(_PAGE),
        js_api=PageApi(app),
        width=1100,
        height=720,
        min_size=(760, 480),
        background_color="#14161a",
    )
    webview.start()
    _finish(app.close)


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
