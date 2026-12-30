"""Turns the Source into text, phrase by phrase, for every Dub."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from itertools import count
from queue import SimpleQueue
from threading import Event, Thread

from rodnoy.language_guard import Heard, LanguageGuard
from rodnoy.phrases import SAMPLE_RATE, WINDOW, Phrase, PhraseCutter
from rodnoy.recognise import Recogniser, SpeechDetector
from rodnoy.source import SourceReader
from rodnoy.terms import TermList

# Goes on counting when another Listener takes over, so a number is never used twice.
_numbers = count(1)

_RETRY_SECONDS = 1

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Utterance:
    """One recognised phrase of the Source."""

    # Counts the phrases, so what a Dub reports can be matched to its phrase.
    number: int
    text: str
    language: str
    # When the speaker finished it, on this PC's monotonic clock.
    ended_at: float
    # How long after that the pause was noticed, and how long Whisper then took.
    cut_seconds: float
    recognise_seconds: float


class Listener:
    """Listens on its own threads until closed, calling `on_utterance` for each phrase."""

    def __init__(
        self,
        source: SourceReader,
        speech_detector: Callable[[], SpeechDetector],
        recogniser: Recogniser,
        guard: LanguageGuard,
        terms: Callable[[], TermList],
        on_utterance: Callable[[Utterance], None],
        on_failure: Callable[[str], None],
    ) -> None:
        self._source = source
        self._speech_detector = speech_detector
        self._recogniser = recogniser
        self._guard = guard
        self._terms = terms
        self._on_utterance = on_utterance
        self._on_failure = on_failure
        self._closed = Event()
        self._phrases: SimpleQueue[tuple[Phrase, float, float] | None] = SimpleQueue()
        # Reading never waits for Whisper, or the Source would lose sound.
        self._threads = [
            Thread(target=self._read, name="source", daemon=True),
            Thread(target=self._recognise, name="whisper", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def close(self) -> None:
        self._closed.set()
        self._source.close()
        for thread in self._threads:
            thread.join()

    def _read(self) -> None:
        while not self._closed.is_set():
            try:
                self._cut_phrases()
            except Exception as error:
                # The Dubs must hear the Source again as soon as this is over.
                _log.exception("Could not listen to the Source")
                self._on_failure(
                    f"Cannot listen to the Source: {str(error) or type(error).__name__}"
                )
                self._closed.wait(_RETRY_SECONDS)
        self._phrases.put(None)

    def _cut_phrases(self) -> None:
        detector = self._speech_detector()
        cutter = PhraseCutter()
        seconds = 0.0
        for window in self._source.windows():
            seconds += WINDOW / SAMPLE_RATE
            phrase = cutter.feed(window, detector.probability(window))
            if phrase:
                now = time.monotonic()
                self._phrases.put((phrase, now - (seconds - phrase.end), now))

    def _recognise(self) -> None:
        while (item := self._phrases.get()) and not self._closed.is_set():
            try:
                self._recognise_phrase(*item)
            except Exception as error:
                # Whatever went wrong with this phrase, the Dubs must go on with the next.
                _log.exception("A phrase could not be recognised")
                self._on_failure(f"Speech recognition failed: {str(error) or type(error).__name__}")

    def _recognise_phrase(self, phrase: Phrase, ended_at: float, cut_at: float) -> None:
        language = ""

        def allows(heard: Heard) -> bool:
            nonlocal language
            language = heard.language
            return self._guard.allows(heard)

        started = time.monotonic()
        text = self._recogniser.recognise(phrase.audio, self._terms(), allows)
        if text:
            self._on_utterance(
                Utterance(
                    number=next(_numbers),
                    text=text,
                    language=language,
                    ended_at=ended_at,
                    cut_seconds=cut_at - ended_at,
                    recognise_seconds=time.monotonic() - started,
                )
            )
