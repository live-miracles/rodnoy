"""What the Operator can do and see: the calls behind the app window."""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import Lock, Thread
from typing import Any, Protocol
from urllib.parse import urlsplit

from rodnoy.download import DownloadError
from rodnoy.dub import DubEvent, Skipped, Spoken, Translated
from rodnoy.languages import LANGUAGES, language_name
from rodnoy.listener import Utterance
from rodnoy.mediamtx import SOURCE_PATH, local_address
from rodnoy.settings import DUCKING, THEMES, Settings, load_settings, save_settings
from rodnoy.storage import set_aside_if_broken
from rodnoy.terms import Term, TermList, is_new_variant
from rodnoy.terms_csv import read_csv, write_csv
from rodnoy.terms_file import from_term, load_terms, save_terms, to_term
from rodnoy.voices import VoiceStore

_KEPT_PHRASES = 200

_log = logging.getLogger(__name__)


class DubEngine(Protocol):
    def open(self, srt_port: int) -> None: ...
    def start(self, language: str, voice: str, settings: Settings) -> None: ...
    def stop(self, language: str) -> None: ...
    def source_is_live(self) -> bool: ...
    def play_file(self, file: Path) -> None: ...
    def stop_file(self) -> None: ...
    def file_is_playing(self) -> bool: ...
    def file_error(self) -> str: ...
    def dub_is_live(self, language: str) -> bool: ...
    def listen_url(self, path: str) -> str: ...
    def preview_url(self) -> str: ...
    def close(self) -> None: ...


@dataclass
class _DubState:
    status: str = "stopped"
    error: str = ""
    delay: float | None = None


class App:
    """Its methods may be called from any thread. A refused action raises ValueError."""

    def __init__(
        self,
        engine: DubEngine,
        folder: Path,
        voices: VoiceStore,
        is_set_up: Callable[[], bool],
    ) -> None:
        self._engine = engine
        self._voices = voices
        self._is_set_up = is_set_up
        self._settings_file = folder / "settings.json"
        self._terms_file = folder / "terms.json"
        self._lock = Lock()
        broken = [
            file.name
            for file, load in (
                (self._settings_file, load_settings),
                (self._terms_file, load_terms),
            )
            if set_aside_if_broken(file, load)
        ]
        self._settings = load_settings(self._settings_file)
        # Replaced as a whole when it changes, so the Dubs always read a complete list.
        self.terms = load_terms(self._terms_file)
        self._dubs = {language: _DubState() for language in self._settings.dubs}
        self._phrases: dict[int, dict[str, Any]] = {}
        self._downloads: dict[str, dict[str, Any]] = {}
        # What the Operator must know, each until it is over; the first for as long as rodnoy runs.
        self._damaged_error = (
            f"Damaged, so rodnoy started without it: {', '.join(broken)}. The damaged file is "
            f"kept in {folder}, with “.broken” after its name."
            if broken
            else ""
        )
        self._port_error = ""
        self._speech_error = ""
        # The file chosen to try rodnoy with; not kept for the next run.
        self._file: Path | None = None
        self.open_port()

    def state(self) -> dict[str, Any]:
        """Everything the window shows."""
        host, port = local_address(), self._settings.srt_port
        server = f"srt://{host}:{port}?streamid="
        source_id = f"publish:{SOURCE_PATH}"
        # Not under the lock, as this asks MediaMTX.
        source_live = self._engine.source_is_live()
        with self._lock:
            return {
                "problems": [
                    problem
                    for problem in (self._damaged_error, self._port_error, self._speech_error)
                    if problem
                ],
                "source": {
                    "live": source_live,
                    "address": f"{server}{source_id}",
                    "host": host,
                    "port": port,
                    "stream_id": source_id,
                    "listen": self._engine.listen_url(SOURCE_PATH),
                    "preview": self._engine.preview_url(),
                },
                "file": {
                    "name": self._file.name if self._file else "",
                    "playing": self._engine.file_is_playing(),
                    "error": self._engine.file_error(),
                },
                "dubs": [
                    {
                        "language": language,
                        "name": language_name(language),
                        "voice": self._settings.dubs[language],
                        "live": self._engine.dub_is_live(language),
                        "address": f"{server}read:{language}",
                        "listen": self._engine.listen_url(language),
                        **asdict(dub),
                    }
                    for language, dub in self._dubs.items()
                ],
                "phrases": [
                    {**phrase, "dubs": {key: dict(dub) for key, dub in phrase["dubs"].items()}}
                    for phrase in self._phrases.values()
                ],
                "downloads": {key: dict(progress) for key, progress in self._downloads.items()},
                "settings": asdict(self._settings),
                "languages": LANGUAGES,
            }

    def start(self, language: str) -> None:
        with self._lock:
            dub = self._dubs[language]
            if dub.status != "stopped":
                return
            if not self._is_set_up():
                dub.error = "Finish the setup first"
                return
            voice = self._settings.dubs[language]
            if not voice:
                dub.error = "Choose a Voice first"
                return
            if not self._voices.is_installed(voice):
                dub.error = "Download its Voice first, under Languages"
                return
            settings = self._settings
            dub.status, dub.error, dub.delay = "starting", "", None

        def action() -> None:
            self._engine.start(language, voice, settings)
            # The Dub is sent through the port, so that is open now.
            self._port_error = ""

        self._in_background(dub, action, then="running")

    def stop(self, language: str) -> None:
        with self._lock:
            dub = self._dubs[language]
            if dub.status != "running":
                return
            dub.status = "stopping"
        self._in_background(dub, lambda: self._engine.stop(language), then="stopped")

    def choose_file(self, file: Path) -> None:
        """Choose a file to play as the Source, in place of one that plays."""
        self._engine.stop_file()
        with self._lock:
            self._file = file

    def play_file(self) -> None:
        with self._lock:
            file = self._file
        if not self._is_set_up():
            raise ValueError("Finish the setup first")
        if file is None:
            raise ValueError("Choose a file first")
        if not file.is_file():
            raise ValueError(f"{file.name} is not there any more")
        # Not under the lock: it takes a second, and the window goes on asking for the state.
        self._engine.play_file(file)

    def stop_file(self) -> None:
        self._engine.stop_file()

    def add_dub(self, language: str) -> None:
        if language not in LANGUAGES:
            raise ValueError(f"Rodnoy does not know the language {language}")
        with self._lock:
            if language not in self._dubs:
                self._save(replace(self._settings, dubs={**self._settings.dubs, language: ""}))
                self._dubs[language] = _DubState()

    def remove_dub(self, language: str) -> None:
        with self._lock:
            if self._dubs[language].status != "stopped":
                raise ValueError("Stop the Dub before removing it")
            dubs = {key: voice for key, voice in self._settings.dubs.items() if key != language}
            self._save(replace(self._settings, dubs=dubs))
            del self._dubs[language]

    def voices(self) -> list[dict[str, Any]]:
        return self._voices.all()

    def choose_voice(self, language: str, key: str) -> None:
        with self._lock:
            if self._dubs[language].status != "stopped":
                raise ValueError("Stop the Dub before changing its Voice")
            if self._voices.language_of(key) != language or not self._voices.is_installed(key):
                raise ValueError("Download this Voice first")
            self._set_voice(language, key)

    def download_voice(self, key: str) -> None:
        with self._lock:
            running = self._downloads.get(key)
            if running is not None and not running["error"]:
                return
            progress = {"received": 0, "total": self._voices.size_of(key), "error": ""}
            self._downloads[key] = progress
        Thread(target=self._download_voice, args=(key, progress), daemon=True).start()

    def uninstall_voice(self, key: str) -> None:
        """Delete a downloaded Voice from this PC. It can be downloaded again."""
        with self._lock:
            for language, chosen in self._settings.dubs.items():
                if chosen == key:
                    name = language_name(language)
                    raise ValueError(f"Choose another Voice for the {name} Dub first")
            self._voices.uninstall(key)

    def download_missing_voices(self) -> None:
        """Get the Voice of every Dub that lacks it, as on a new PC."""
        for voice in self._settings.dubs.values():
            if voice in self._voices and not self._voices.is_installed(voice):
                self.download_voice(voice)

    def ollama(self) -> tuple[str, str]:
        """The address of Ollama and the translation model."""
        return self._settings.ollama_url.rstrip("/"), self._settings.ollama_model

    def _download_voice(self, key: str, progress: dict[str, Any]) -> None:
        try:
            self._voices.download(key, lambda received: progress.update(received=received))
        except (DownloadError, OSError) as error:
            progress["error"] = str(error)
            return
        with self._lock:
            del self._downloads[key]
            language = self._voices.language_of(key)
            if language is not None and self._settings.dubs.get(language) == "":
                self._set_voice(language, key)

    def _set_voice(self, language: str, key: str) -> None:
        self._save(replace(self._settings, dubs={**self._settings.dubs, language: key}))
        self._dubs[language].error = ""

    def choose_theme(self, theme: str) -> None:
        """Change the window's look, which may be done while Dubs run."""
        if theme not in THEMES:
            raise ValueError(f"Rodnoy has no {theme} theme")
        with self._lock:
            self._save(replace(self._settings, theme=theme))

    def choose_headphones(self, name: str) -> None:
        """Choose the sound device to listen on, which may be done while Dubs run."""
        with self._lock:
            self._save(replace(self._settings, headphones=name))

    def set_ducking(self, changes: Mapping[str, object]) -> None:
        """Change whether and how the Operator hears the Source lower while the Dub speaks."""
        with self._lock:
            changed = self._settings
            for name, value in changes.items():
                if name == "ducking" and isinstance(value, bool):
                    changed = replace(changed, ducking=value)
                elif name in DUCKING and isinstance(value, int) and not isinstance(value, bool):
                    low, high = DUCKING[name]
                    if not low <= value <= high:
                        raise ValueError(f"Choose a value from {low} to {high}")
                    changed = replace(changed, **{name: value})
                else:
                    raise ValueError(f"{value!r} does not work as the setting {name}")
            if changed.duck_reduced_db > changed.duck_full_db:
                raise ValueError("The Source must not be louder while the Dub speaks")
            self._save(changed)

    def set_volume(self, of: str, percent: int) -> None:
        """Set how loud the Operator hears the `source` or the `dub`."""
        if not 0 <= percent <= 100:
            raise ValueError("The volume goes from 0 to 100")
        with self._lock:
            match of:
                case "source":
                    self._save(replace(self._settings, source_volume=percent))
                case "dub":
                    self._save(replace(self._settings, dub_volume=percent))
                case _:
                    raise ValueError(f"{of} has no volume")

    def theme(self) -> str:
        return self._settings.theme

    def save_settings(self, changes: Mapping[str, object]) -> None:
        with self._lock:
            if not self._all_stopped():
                raise ValueError("Stop every Dub before changing the settings")
            self._save(_changed(self._settings, changes))
        self.open_port()

    def term_list(self) -> list[dict[str, Any]]:
        return [from_term(term) for term in self.terms.terms]

    def save_terms(self, entries: Sequence[Mapping[str, Any]]) -> None:
        """Replace the Term list. The Dubs use it from the next phrase on."""
        with self._lock:
            self._keep_terms([to_term(entry) for entry in entries])

    def add_variant(self, source: str, heard: str) -> None:
        """Teach a term what speech recognition wrote instead of it."""
        variant = heard.strip(' \t\n.,;:!?…"“”«»()')
        with self._lock:
            terms = [
                replace(term, variants=(*term.variants, variant))
                if term.source == source and is_new_variant(term, variant)
                else term
                for term in self.terms.terms
            ]
            self._keep_terms(terms)

    def import_terms(self, text: str) -> None:
        """Add the terms of a CSV file. A term already in the list is replaced."""
        imported = {term.source.casefold(): term for term in read_csv(text)}
        with self._lock:
            kept = {term.source.casefold(): term for term in self.terms.terms}
            self._keep_terms(list({**kept, **imported}.values()))

    def export_terms(self) -> str:
        return write_csv(self.terms.terms)

    def _keep_terms(self, terms: Sequence[Term]) -> None:
        seen: set[str] = set()
        for term in terms:
            if not term.source:
                raise ValueError("A term needs its spoken form")
            if term.source.casefold() in seen:
                raise ValueError(f"“{term.source}” is in the list twice")
            seen.add(term.source.casefold())
        updated = TermList(terms)
        save_terms(self._terms_file, updated)
        self.terms = updated

    def all_stopped(self) -> bool:
        with self._lock:
            return self._all_stopped()

    def _all_stopped(self) -> bool:
        return all(dub.status == "stopped" for dub in self._dubs.values())

    def close(self) -> None:
        self._engine.close()

    def on_failure(self, message: str) -> None:
        """Show what stops every Dub, until speech is recognised again."""
        with self._lock:
            self._speech_error = message

    def on_utterance(self, utterance: Utterance) -> None:
        with self._lock:
            self._speech_error = ""
            self._phrases[utterance.number] = {
                "number": utterance.number,
                "text": utterance.text,
                "language": utterance.language,
                "dubs": {},
            }
            while len(self._phrases) > _KEPT_PHRASES:
                del self._phrases[next(iter(self._phrases))]

    def on_dub(self, language: str, event: DubEvent) -> None:
        with self._lock:
            match event:
                case Translated(utterance, translation, translate_seconds, speak_seconds):
                    _log.info(
                        "phrase %d %s: pause %.2f s, Whisper %.2f s, translation %.2f s, "
                        "Voice %.2f s",
                        *(utterance.number, language, utterance.cut_seconds),
                        *(utterance.recognise_seconds, translate_seconds, speak_seconds),
                    )
                    self._show(utterance.number, language, text=translation, status="waiting")
                case Spoken(number, _, delay):
                    _log.info("phrase %d %s: spoken %.2f s behind", number, language, delay)
                    self._show(number, language, status="spoken", delay=delay)
                    if language in self._dubs:
                        self._dubs[language].delay = delay
                case Skipped(number, _, reason):
                    _log.warning("phrase %d %s: left out, %s", number, language, reason)
                    self._show(number, language, status=reason)

    def _show(self, number: int, language: str, **changes: object) -> None:
        phrase = self._phrases.get(number)
        if phrase is not None:
            shown = phrase["dubs"].setdefault(language, {"text": "", "status": "", "delay": None})
            shown.update(changes)

    def _save(self, settings: Settings) -> None:
        save_settings(self._settings_file, settings)
        self._settings = settings

    def open_port(self) -> None:
        """Receive the Source, so that it can connect before any Dub runs."""
        if not self._is_set_up():
            return
        try:
            self._engine.open(self._settings.srt_port)
            self._port_error = ""
        except Exception as error:
            # Shown in the window, where the Operator can choose another port.
            self._port_error = str(error) or type(error).__name__

    def _in_background(self, dub: _DubState, action: Callable[[], None], then: str) -> None:
        def run() -> None:
            status, error = then, ""
            try:
                action()
            except Exception as failure:
                # Whatever went wrong, the Operator must see it and be able to try again.
                status, error = "stopped", str(failure) or type(failure).__name__
                _log.exception("A Dub could not be %s", then)
            with self._lock:
                dub.status, dub.error = status, error

        Thread(target=run, daemon=True).start()


def _changed(settings: Settings, changes: Mapping[str, object]) -> Settings:
    changed = settings
    for name, value in changes.items():
        match name, value:
            case "srt_port", int() if 0 < value < 65536 and not isinstance(value, bool):
                changed = replace(changed, srt_port=value)
            case "ollama_url", str() if _is_web_address(value.strip()):
                changed = replace(changed, ollama_url=value.strip())
            case "ollama_model", str() if value.strip():
                changed = replace(changed, ollama_model=value.strip())
            case "subject", str():
                changed = replace(changed, subject=" ".join(value.split()))
            case "polite", bool():
                changed = replace(changed, polite=value)
            case "source_language", str() if value in LANGUAGES:
                changed = replace(changed, source_language=value)
            case "translate_others", bool():
                changed = replace(changed, translate_others=value)
            case _:
                raise ValueError(f"{value!r} does not work as the setting {name}")
    return changed


def _is_web_address(text: str) -> bool:
    parts = urlsplit(text)
    return parts.scheme in ("http", "https") and bool(parts.hostname)
