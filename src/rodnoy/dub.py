"""One Dub: translates what the Listener hears, speaks it and sends it."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from queue import SimpleQueue
from threading import Thread

from rodnoy.listener import Utterance
from rodnoy.terms import TermList
from rodnoy.timeline import Block, Speech, Timeline, is_too_late
from rodnoy.translate import TranslationError, Translator
from rodnoy.voice import Voice, VoiceError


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
    def __init__(
        self,
        language: str,
        translator: Translator,
        voice: Voice,
        terms: Callable[[], TermList],
        report: Callable[[DubEvent], None],
    ) -> None:
        self.timeline = Timeline(voice.sample_rate)
        self._language = language
        self._translator = translator
        self._voice = voice
        self._terms = terms
        self._report = report
        self._utterances: SimpleQueue[Utterance | None] = SimpleQueue()
        self._thread = Thread(target=self._run, name=f"dub {language}", daemon=True)
        self._thread.start()

    def hear(self, utterance: Utterance) -> None:
        self._utterances.put(utterance)

    def on_block(self, block: Block) -> None:
        for speech in block.skipped:
            self._report(Skipped(speech.phrase, speech.text, "too late"))
        if block.started:
            self._report(Spoken(block.started.phrase, block.started.text, block.delay))

    def close(self) -> None:
        self._utterances.put(None)
        self._thread.join()

    def _run(self) -> None:
        while utterance := self._utterances.get():
            if is_too_late(utterance.ended_at, time.monotonic()) and not self._utterances.empty():
                self._report(Skipped(utterance.number, utterance.text, "too late"))
                continue
            try:
                self._dub(utterance)
            except (TranslationError, VoiceError) as error:
                self._report(Skipped(utterance.number, utterance.text, str(error)))

    def _dub(self, utterance: Utterance) -> None:
        started = time.monotonic()
        terms = self._terms()
        translation = self._translator.translate(utterance.text, terms, utterance.language)
        translated = time.monotonic()
        read_aloud = terms.pronounce(translation, self._language)
        audio = self._voice.speak(read_aloud, self.timeline.speed())
        spoken = time.monotonic()
        self._report(Translated(utterance, translation, translated - started, spoken - translated))
        self.timeline.add(Speech(utterance.number, translation, audio, utterance.ended_at))
