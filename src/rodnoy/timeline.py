"""Turns spoken phrases into a Dub's sound, which never stops."""

from collections import deque
from dataclasses import dataclass, field
from threading import Lock

import numpy as np
from numpy.typing import NDArray

type Samples = NDArray[np.int16]

# A phrase that ended this long ago is given up if it had to wait behind another one, or if a
# newer one waits. One that came late by itself is spoken, so a slow PC never silences a Dub.
TOO_LATE_SECONDS = 5
# Seconds of speech waiting to be spoken, and how fast the next phrase should then be.
_SPEEDS = ((1.5, 1.2), (0.3, 1.1), (0.0, 1.0))
_TEXT_STAYS_SECONDS = 4


@dataclass(frozen=True)
class Speech:
    """One translated phrase, spoken by the Dub's Voice."""

    # The number of the phrase it translates.
    phrase: int
    text: str
    audio: Samples
    # When the speaker finished the phrase, on this PC's monotonic clock.
    ended_at: float


@dataclass(frozen=True)
class Block:
    """The next piece of a Dub: its sound and the text to show with it."""

    audio: Samples
    text: str
    # The phrase that starts in this block, and how far it is behind the speaker.
    started: Speech | None = None
    delay: float = 0.0
    skipped: list[Speech] = field(default_factory=list)


class Timeline:
    """A queue of phrases, read in real time. Safe to fill and read on different threads."""

    def __init__(self, sample_rate: int) -> None:
        self._sample_rate = sample_rate
        self._lock = Lock()
        self._waiting: deque[Speech] = deque()
        self._rest: Samples = np.zeros(0, dtype=np.int16)
        self._text = ""
        self._spoken_at = 0.0
        # Whether the last block held speech.
        self._speaking = False

    def add(self, speech: Speech) -> None:
        with self._lock:
            self._waiting.append(speech)

    def drain(self) -> list[Speech]:
        """Take out the phrases that have not started."""
        with self._lock:
            waiting = list(self._waiting)
            self._waiting.clear()
            return waiting

    def speed(self) -> float:
        """How fast to speak the next phrase: faster while the Dub is behind."""
        with self._lock:
            samples = len(self._rest) + sum(len(speech.audio) for speech in self._waiting)
        seconds = samples / self._sample_rate
        return next(speed for behind, speed in _SPEEDS if seconds >= behind)

    def next(self, samples: int, now: float) -> Block:
        """The next block of sound: speech if there is any, silence otherwise."""
        with self._lock:
            started, skipped = None, []
            if not len(self._rest):
                spare = 0 if self._speaking else 1
                while len(self._waiting) > spare and is_too_late(self._waiting[0].ended_at, now):
                    skipped.append(self._waiting.popleft())
                if self._waiting:
                    started = self._waiting.popleft()
                    self._rest = started.audio
                    self._text = started.text
            audio = np.zeros(samples, dtype=np.int16)
            self._speaking = len(self._rest) > 0
            if len(self._rest):
                spoken = self._rest[:samples]
                audio[: len(spoken)] = spoken
                self._rest = self._rest[samples:]
                self._spoken_at = now
            elif now - self._spoken_at > _TEXT_STAYS_SECONDS:
                self._text = ""
            delay = now - started.ended_at if started else 0.0
            return Block(audio, self._text, started, delay, skipped)


def is_too_late(ended_at: float, now: float) -> bool:
    return now - ended_at > TOO_LATE_SECONDS
