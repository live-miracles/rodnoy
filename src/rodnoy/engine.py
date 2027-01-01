"""Runs the Dubs, and what they share: MediaMTX, the Source and Whisper."""

import contextlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Lock

from rodnoy import paths
from rodnoy.dub import Dub, DubEvent
from rodnoy.language_guard import LanguageGuard
from rodnoy.listener import Listener, Utterance
from rodnoy.mediamtx import SOURCE_PATH, MediaMtx, MediaMtxError
from rodnoy.player import FilePlayer
from rodnoy.recognise import Recogniser, SpeechDetector
from rodnoy.sender import Sender
from rodnoy.settings import Settings
from rodnoy.source import SourceReader
from rodnoy.terms import TermList
from rodnoy.timeline import Block
from rodnoy.translate import TranslationError, Translator
from rodnoy.voice import Voice


class Programs:
    """Makes everything that needs the GPU or another program. Tests replace it."""

    def mediamtx(self, srt_port: int) -> MediaMtx:
        return MediaMtx(paths.MEDIAMTX, paths.FFMPEG, paths.HOME, srt_port)

    def source(self, url: str) -> SourceReader:
        return SourceReader(paths.FFMPEG, url)

    def player(self, file: Path, url: str) -> FilePlayer:
        return FilePlayer(paths.FFMPEG, file, url, paths.HOME / "player.log")

    def speech_detector(self) -> SpeechDetector:
        return SpeechDetector()

    def recogniser(self) -> Recogniser:
        return Recogniser(paths.WHISPER)

    def voice(self, key: str) -> Voice:
        return Voice(paths.PIPER_PYTHON, paths.VOICES / f"{key}.onnx")

    def sender(
        self, url: str, language: str, sample_rate: int, read: Callable[[int], Block]
    ) -> Sender:
        return Sender(paths.FFMPEG, url, language, sample_rate, paths.HOME, read)


class Engine:
    """Starts and stops Dubs. Its methods may take a while and may be called from any thread."""

    def __init__(
        self,
        programs: Programs,
        terms: Callable[[], TermList],
        on_utterance: Callable[[Utterance], None],
        on_dub: Callable[[str, DubEvent], None],
        on_failure: Callable[[str], None],
    ) -> None:
        self._programs = programs
        self._terms = terms
        self._on_utterance = on_utterance
        self._on_dub = on_dub
        self._on_failure = on_failure
        self._lock = Lock()
        self._mediamtx: MediaMtx | None = None
        self._recogniser: Recogniser | None = None
        self._listener: Listener | None = None
        self._dubs: dict[str, Dub] = {}
        # Apart from the other lock, so a file can start and stop while a Dub loads its models.
        self._player_lock = Lock()
        self._player: FilePlayer | None = None

    def open(self, srt_port: int) -> None:
        """Start receiving on this SRT port, so the Source can connect before any Dub runs."""
        with self._lock:
            if self._mediamtx and self._mediamtx.srt_port == srt_port:
                return
            if self._mediamtx:
                # The file is sent to the port that is about to close.
                self.stop_file()
                self._mediamtx.close()
                self._mediamtx = None
            self._mediamtx = self._programs.mediamtx(srt_port)

    def play_file(self, file: Path) -> None:
        """Send a file as the Source, unless a Source is already being sent."""
        with self._player_lock:
            mediamtx = self._mediamtx
            if not mediamtx:
                raise ValueError("Rodnoy is not receiving on its SRT port")
            self._close_player()
            if mediamtx.is_published(SOURCE_PATH):
                raise ValueError("A live Source is connected. Stop sending it to play a file.")
            self._player = self._programs.player(file, mediamtx.url("publish", SOURCE_PATH))

    def stop_file(self) -> None:
        with self._player_lock:
            self._close_player()

    def _close_player(self) -> None:
        if self._player:
            self._player.close()
            self._player = None

    def start(self, language: str, voice: str, settings: Settings) -> None:
        self.open(settings.srt_port)
        with self._lock:
            assert self._mediamtx
            dub, recogniser = self._load(
                language, voice, settings, self._mediamtx.url("publish", language)
            )
            # A new dict, because the Listener's thread may be reading the old one.
            self._dubs = {**self._dubs, language: dub}
            if not self._listener:
                self._listener = Listener(
                    self._programs.source(self._mediamtx.url("read", SOURCE_PATH)),
                    self._programs.speech_detector,
                    recogniser,
                    LanguageGuard(settings.source_language, settings.translate_others),
                    self._terms,
                    self._hear,
                    self._on_failure,
                )

    def _load(
        self, language: str, voice: str, settings: Settings, url: str
    ) -> tuple[Dub, Recogniser]:
        translator = Translator(
            settings.ollama_url,
            settings.ollama_model,
            settings.source_language,
            language,
            settings.subject,
            settings.polite,
        )
        with ThreadPoolExecutor() as pool:
            loading_voice = pool.submit(self._programs.voice, voice)
            try:
                # Before Whisper, so Ollama finds enough free GPU memory for the whole model.
                translator.load()
                self._recogniser = self._recogniser or self._programs.recogniser()
                dub = Dub(
                    language,
                    translator,
                    loading_voice.result(),
                    self._terms,
                    lambda event: self._on_dub(language, event),
                    partial(self._programs.sender, url, language),
                )
            except Exception:
                if not loading_voice.exception():
                    loading_voice.result().close()
                self._release_if_unused(translator)
                raise
            return dub, self._recogniser

    def stop(self, language: str) -> None:
        with self._lock:
            self._stop(language)

    def _stop(self, language: str) -> None:
        dub = self._dubs[language]
        self._dubs = {key: other for key, other in self._dubs.items() if key != language}
        dub.close()
        if not self._dubs and self._listener:
            self._listener.close()
            self._listener = None
        self._release_if_unused(dub.translator)

    def _release_if_unused(self, translator: Translator) -> None:
        if not self._dubs:
            with contextlib.suppress(TranslationError):
                translator.release()

    # The window asks for these many times a second, so they must not wait for the lock.
    def source_is_live(self) -> bool:
        """Whether a Source is being sent, whether or not a Dub reads it."""
        mediamtx = self._mediamtx
        if not mediamtx:
            return False
        try:
            return mediamtx.is_published(SOURCE_PATH)
        except MediaMtxError:
            return False

    def listen_url(self, path: str) -> str:
        """Where the window can hear the Source or a Dub, or nothing while the port is closed."""
        mediamtx = self._mediamtx
        return mediamtx.listen_url(path) if mediamtx else ""

    def preview_url(self) -> str:
        """Where the window can see the Source, or nothing while the port is closed."""
        mediamtx = self._mediamtx
        return mediamtx.preview_url() if mediamtx else ""

    def dub_is_live(self, language: str) -> bool:
        dub = self._dubs.get(language)
        return dub is not None and dub.connected

    def file_is_playing(self) -> bool:
        player = self._player
        return player is not None and player.playing

    def file_error(self) -> str:
        player = self._player
        return player.error if player else ""

    def close(self) -> None:
        # Waits for a Dub that is stopping, or rodnoy could end before Ollama unloads the model.
        with self._lock:
            for language in list(self._dubs):
                self._stop(language)
            self.stop_file()
            if self._mediamtx:
                self._mediamtx.close()

    def _hear(self, utterance: Utterance) -> None:
        self._on_utterance(utterance)
        for dub in self._dubs.values():
            dub.hear(utterance)
