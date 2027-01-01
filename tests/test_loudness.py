import numpy as np
import pytest

from rodnoy.loudness import even_out

RATE = 1000


def tone(level: float, seconds: float = 1.0) -> np.ndarray:
    times = np.arange(round(seconds * RATE))
    return (np.cos(times * np.pi / 4) * level * 32767).astype(np.int16)


def peak_db(audio: np.ndarray) -> float:
    return float(20 * np.log10(np.abs(audio.astype(float)).max() / 32767))


@pytest.mark.parametrize("level", [1.0, 0.5, 0.1])
def test_every_phrase_gets_the_same_peak(level: float) -> None:
    assert -6 <= peak_db(even_out(tone(level), RATE)) <= -5


def test_near_silence_is_not_turned_into_noise() -> None:
    assert peak_db(even_out(tone(0.001), RATE)) < -30


def test_a_phrase_starts_and_ends_softly() -> None:
    audio = even_out(tone(1.0), RATE)

    assert audio[0] == audio[-1] == 0


@pytest.mark.parametrize("samples", [0, 1, 5])
def test_silence_and_tiny_phrases_keep_their_length(samples: int) -> None:
    assert len(even_out(np.zeros(samples, dtype=np.int16), RATE)) == samples
    assert len(even_out(np.ones(samples, dtype=np.int16), RATE)) == samples
