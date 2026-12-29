"""Speech recognition with Whisper, and speech detection with Silero VAD."""

import os
import site
from collections.abc import Callable
from pathlib import Path

import numpy as np

from rodnoy.language_guard import Heard
from rodnoy.phrases import SAMPLE_RATE, WINDOW, Audio
from rodnoy.terms import TermList

# Whisper's average log-probability for text it made up, for example from music.
_MADE_UP = -1.0


class SpeechDetector:
    """Silero VAD, fed one window at a time."""

    def __init__(self) -> None:
        from faster_whisper.utils import get_assets_path
        from faster_whisper.vad import SileroVADModel

        self._session = SileroVADModel(str(Path(get_assets_path()) / "silero_vad_v6.onnx")).session
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        # The model also wants the last samples of the window before.
        self._context = np.zeros(64, dtype=np.float32)

    def probability(self, window: Audio) -> float:
        """How likely it is that the window holds speech, 0 to 1."""
        assert len(window) == WINDOW
        audio = np.concatenate([self._context, window])[np.newaxis]
        self._context = window[-64:]
        output, self._h, self._c = self._session.run(
            None, {"input": audio, "h": self._h, "c": self._c}
        )
        return float(np.asarray(output).item())


class Recogniser:
    def __init__(self, model_folder: Path) -> None:
        _add_cuda_to_path()
        from faster_whisper import WhisperModel

        # 8-bit weights leave room for the translation model on an 8 GB GPU.
        self._model = WhisperModel(str(model_folder), device="cuda", compute_type="int8_float16")
        # The first run is slow, so it is spent on silence rather than on the first phrase.
        self.recognise(np.zeros(SAMPLE_RATE, dtype=np.float32), TermList(), lambda _: True)

    def recognise(self, audio: Audio, terms: TermList, allows: Callable[[Heard], bool]) -> str:
        """The phrase's text; empty if `allows` refuses its language or nothing was said."""
        segments, info = self._model.transcribe(
            audio,
            beam_size=5,
            temperature=0,
            condition_on_previous_text=False,
            without_timestamps=True,
            hotwords=", ".join(term.source for term in terms.terms) or None,
        )
        seconds = len(audio) / SAMPLE_RATE
        if not allows(Heard(info.language, info.language_probability, seconds)):
            return ""
        # The segments are recognised only now, while they are read.
        text = " ".join(
            segment.text.strip() for segment in segments if segment.avg_logprob > _MADE_UP
        )
        return terms.correct(text)


def _add_cuda_to_path() -> None:
    """Let Whisper find the CUDA libraries, which pip packages install among Python's own."""
    folders = [
        str(folder)
        for packages in site.getsitepackages()
        for folder in Path(packages).glob("nvidia/*/bin")
    ]
    os.environ["PATH"] = os.pathsep.join([*folders, os.environ.get("PATH", "")])
