"""Cuts a stream of speech into phrases at the speaker's pauses."""

from collections import deque
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

SAMPLE_RATE = 16_000
# Silero VAD judges speech in windows of this many samples, 32 ms.
WINDOW = 512

type Audio = NDArray[np.float32]


@dataclass(frozen=True)
class Phrase:
    """What was said between two pauses. Times are seconds since the Source started."""

    audio: Audio
    start: float
    end: float


def _windows(seconds: float) -> int:
    return round(seconds * SAMPLE_RATE / WINDOW)


# Speech starts above START and is over once it stays below STOP.
_START = 0.5
_STOP = 0.35
# Shorter pauses often come in the middle of a sentence, and Whisper then ends it with a full stop.
_PAUSE = _windows(0.6)
_SHORTEST = _windows(0.25)
_LONGEST = _windows(8)
# Quiet audio kept around the speech, so soft first and last sounds are not lost.
_MARGIN = _windows(0.2)


class PhraseCutter:
    def __init__(self) -> None:
        self._before: deque[tuple[Audio, float]] = deque(maxlen=_MARGIN)
        self._windows: list[tuple[Audio, float]] = []
        self._fed = 0
        self._quiet = 0
        # The phrase goes on from one that was cut without a pause.
        self._continues = False

    @property
    def speaking(self) -> bool:
        """Whether a phrase has begun and not ended yet."""
        return bool(self._windows) or self._continues

    def feed(self, window: Audio, probability: float) -> Phrase | None:
        """Take the next window with its speech probability; return a phrase that just ended."""
        self._fed += 1
        if not self._windows and not self._continues:
            if probability < _START:
                self._before.append((window, probability))
                return None
            self._windows = [*self._before]
            self._before.clear()

        self._windows.append((window, probability))
        self._quiet = self._quiet + 1 if probability < _STOP else 0
        if self._quiet >= _PAUSE:
            return self._end_at_pause()
        if len(self._windows) >= _LONGEST:
            return self._cut_without_pause()
        return None

    def _end_at_pause(self) -> Phrase | None:
        kept = self._windows[: len(self._windows) - self._quiet + _MARGIN]
        phrase = self._phrase(kept, end=self._fed - self._quiet)
        speech = sum(probability >= _STOP for _, probability in self._windows)
        is_phrase = speech >= (1 if self._continues else _SHORTEST)
        self._windows = []
        self._quiet = 0
        self._continues = False
        return phrase if is_phrase else None

    def _cut_without_pause(self) -> Phrase:
        """Cut after the quietest window of the second half; the rest starts the next phrase."""
        half = len(self._windows) // 2
        cut = 1 + min(
            range(half, len(self._windows)), key=lambda index: (self._windows[index][1], -index)
        )
        rest = self._windows[cut:]
        phrase = self._phrase(self._windows[:cut], end=self._fed - len(rest))
        self._windows = rest
        self._quiet = min(self._quiet, len(rest))
        self._continues = True
        return phrase

    def _phrase(self, windows: list[tuple[Audio, float]], end: int) -> Phrase:
        first = self._fed - len(self._windows)
        return Phrase(
            audio=np.concatenate([window for window, _ in windows]),
            start=first * WINDOW / SAMPLE_RATE,
            end=end * WINDOW / SAMPLE_RATE,
        )
