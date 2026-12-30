"""One Dub: translates what the Listener hears, speaks it and sends it."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from queue import SimpleQueue
from threading import Event, Thread

from rodnoy.listener import Utterance
from rodnoy.sender import Sender
from rodnoy.terms import TermList
from rodnoy.timeline import Block, Speech, Timeline, is_too_late
from rodnoy.translate import Translator
from rodnoy.voice import Voice

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Translated:
    utterance: Utterance
    translation: str
    translate_seconds: float
    speak_seconds: float


@dataclass(frozen=True)
class Spoken:
    """The Dub has started to speak a phrase, `delay` seconds after the speaker finished it."""

    phrase: int
    translation: str
    delay: float


@dataclass(frozen=True)
class Skipped:
    """A phrase the Dub left out, because it was too late or because a step failed."""

    phrase: int
    text: str
    reason: str


type DubEvent = Translated | Spoken | Skipped


class Dub:
    """Runs on its own threads until closed, and closes its Voice too."""

    def __init__(
        self,
        language: str,
        translator: Translator,
        voice: Voice,
        terms: Callable[[], TermList],
        report: Callable[[DubEvent], None],
        # Starts to send, given the sample rate and what to read each block from.
        send: Callable[[int, Callable[[int], Block]], Sender],
    ) -> None:
        self.translator = translator
        self._timeline = Timeline(voice.sample_rate)
        self._language = language
        self._voice = voice
        self._terms = terms
        self._report = report
        self._utterances: SimpleQueue[Utterance | None] = SimpleQueue()
        self._closed = Event()
        # Before the thread, so nothing is left running if it fails.
        self._sender = send(voice.sample_rate, self._next_block)
        self._thread = Thread(target=self._run, name=f"dub {language}", daemon=True)
        self._thread.start()

    @property
    def connected(self) -> bool:
        return self._sender.connected

    def hear(self, utterance: Utterance) -> None:
        self._utterances.put(utterance)

    def _next_block(self, samples: int) -> Block:
        block = self._timeline.next(samples, time.monotonic())
        for speech in block.skipped:
            self._report(Skipped(speech.phrase, speech.text, "too late"))
        if block.started:
            self._report(Spoken(block.started.phrase, block.started.text, block.delay))
        return block

    def close(self) -> None:
        self._closed.set()
        # The sender first, so vMix sees at once that the Dub has stopped.
        self._sender.close()
        self._utterances.put(None)
        self._thread.join()
        self._voice.close()
        for speech in self._timeline.drain():
            self._report(Skipped(speech.phrase, speech.text, "the Dub was stopped"))

    def _run(self) -> None:
        while (utterance := self._utterances.get()) and not self._closed.is_set():
            if is_too_late(utterance.ended_at, time.monotonic()) and not self._utterances.empty():
                self._report(Skipped(utterance.number, utterance.text, "too late"))
                continue
            try:
                self._dub(utterance)
            except Exception as error:
                # Whatever went wrong with this phrase, the Dub must go on with the next.
                _log.exception("Phrase %d could not be dubbed", utterance.number)
                reason = str(error) or type(error).__name__
                self._report(Skipped(utterance.number, utterance.text, reason))

    def _dub(self, utterance: Utterance) -> None:
        started = time.monotonic()
        terms = self._terms()
        translation = self.translator.translate(utterance.text, terms, utterance.language)
        translated = time.monotonic()
        read_aloud = terms.pronounce(translation, self._language)
        audio = self._voice.speak(read_aloud, self._timeline.speed())
        spoken = time.monotonic()
        self._report(Translated(utterance, translation, translated - started, spoken - translated))
        self._timeline.add(Speech(utterance.number, translation, audio, utterance.ended_at))
