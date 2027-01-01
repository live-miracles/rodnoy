"""Gives every spoken phrase the same level, and soft edges."""

import numpy as np

from rodnoy.timeline import Samples

# Where the highest peak of a phrase ends up: the middle of the range that vmix-master's AutoGain
# keeps a voice in. That script follows a live voice in small steps, but a phrase is known whole.
_PEAK_DB = -5.5
_MOST_GAIN_DB = 24
_FADE_SECONDS = 0.01


def even_out(audio: Samples, sample_rate: int) -> Samples:
    """Bring the phrase's highest peak to the same level as every other's, and fade its edges."""
    sound = audio.astype(np.float32)
    highest = float(np.abs(sound).max(initial=0))
    if not highest:
        return audio
    wanted = np.iinfo(np.int16).max * 10 ** (_PEAK_DB / 20)
    sound *= min(wanted / highest, 10 ** (_MOST_GAIN_DB / 20))
    # Some Voices begin and end in the middle of a sound, which is heard as a click.
    fade = min(round(sample_rate * _FADE_SECONDS), len(sound) // 2)
    ramp = np.linspace(0, 1, fade, dtype=np.float32)
    sound[:fade] *= ramp
    sound[len(sound) - fade :] *= ramp[::-1]
    return sound.round().astype(np.int16)
