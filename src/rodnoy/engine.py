"""Runs the Dubs, and what they share: MediaMTX, the Source and Whisper."""

import contextlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock

from rodnoy import paths
from rodnoy.dub import Dub, DubEvent
from rodnoy.language_guard import LanguageGuard
from rodnoy.listener import Listener, Utterance
from rodnoy.mediamtx import SOURCE_PATH, MediaMtx
from rodnoy.recognise import Recogniser
from rodnoy.sender import Sender
from rodnoy.settings import Settings
from rodnoy.source import SourceReader
from rodnoy.terms import TermList
from rodnoy.translate import TranslationError, Translator
from rodnoy.voice import Voice


@dataclass(frozen=True)
class _Running:
    translator: Translator
    voice: Voice
    dub: Dub
    sender: Sender

    def close(self) -> None:
        # The sender first, so vMix sees at once that the Dub has stopped.
        self.sender.close()
        self.dub.close()
        self.voice.close()


class Engine:
    """Starts and stops Dubs. Its methods may take a while and may be called from any thread."""

    def __init__(
        self,
        terms: Callable[[], TermList],
        on_utterance: Callable[[Utterance], None],
        on_dub: Callable[[str, DubEvent], None],
        on_failure: Callable[[str], None],
    ) -> None:
        self._terms = terms
        self._on_utterance = on_utterance
        self._on_dub = on_dub
        self._on_failure = on_failure
        self._lock = Lock()
        self._mediamtx: MediaMtx | None = None
        self._recogniser: Recogniser | None = None
        self._source: SourceReader | None = None
        self._listener: Listener | None = None
        self._dubs: dict[str, _Running] = {}

    def open(self, srt_port: int) -> None:
        """Start receiving on this SRT port, so the Source can connect before any Dub runs."""
        with self._lock:
            if self._mediamtx and self._mediamtx.srt_port == srt_port:
                return
            if self._mediamtx:
                self._mediamtx.close()
                self._mediamtx = None
            self._mediamtx = MediaMtx(paths.MEDIAMTX, paths.HOME, srt_port)

    def start(self, language: str, voice: str, settings: Settings) -> None:
        self.open(settings.srt_port)
        with self._lock:
            assert self._mediamtx
            translator = Translator(
                settings.ollama_url, settings.ollama_model, settings.source_language, language
            )
            loaded_voice, recogniser = self._load(translator, voice)
            dub = Dub(
                language,
                translator,
                loaded_voice,
                self._terms,
                lambda event: self._on_dub(language, event),
            )
            sender = Sender(
                paths.FFMPEG,
                self._mediamtx.url("publish", language),
                language,
                dub.timeline,
                loaded_voice.sample_rate,
                paths.HOME,
                dub.on_block,
            )
            # A new dict, because the Listener's thread may be reading the old one.
            self._dubs = {**self._dubs, language: _Running(translator, loaded_voice, dub, sender)}
            if not self._listener:
                self._source = SourceReader(paths.FFMPEG, self._mediamtx.url("read", SOURCE_PATH))
                self._listener = Listener(
                    self._source,
                    recogniser,
                    LanguageGuard(settings.source_language, settings.translate_others),
                    self._terms,
                    self._hear,
                    self._on_failure,
                )

    def _load(self, translator: Translator, voice: str) -> tuple[Voice, Recogniser]:
        with ThreadPoolExecutor() as pool:
            loading_voice = pool.submit(Voice, paths.PIPER_PYTHON, paths.VOICES / f"{voice}.onnx")
            try:
                # Before Whisper, so Ollama finds enough free GPU memory for the whole model.
                translator.load()
                self._recogniser = self._recogniser or Recogniser(paths.WHISPER)
            except Exception:
                loading_voice.result().close()
                raise
            return loading_voice.result(), self._recogniser

    def stop(self, language: str) -> None:
        with self._lock:
            running = self._dubs[language]
            self._dubs = {key: dub for key, dub in self._dubs.items() if key != language}
            running.close()
            if not self._dubs and self._listener:
                self._listener.close()
                self._listener = None
                self._source = None
                with contextlib.suppress(TranslationError):
                    running.translator.release()

    def source_is_live(self) -> bool:
        source = self._source
        return source is not None and source.connected

    def dub_is_live(self, language: str) -> bool:
        running = self._dubs.get(language)
        return running is not None and running.sender.connected

    def close(self) -> None:
        for language in list(self._dubs):
            self.stop(language)
        if self._mediamtx:
            self._mediamtx.close()

    def _hear(self, utterance: Utterance) -> None:
        self._on_utterance(utterance)
        for running in self._dubs.values():
            running.dub.hear(utterance)
