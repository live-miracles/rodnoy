"""Speaks text with a Piper Voice."""

import io
import json
import socket
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

from rodnoy import processes
from rodnoy.storage import read_json
from rodnoy.timeline import Samples

_START_SECONDS = 60
_SENTENCE_PAUSE = 0.2


class VoiceError(Exception):
    """Piper did not start or did not speak."""


class Voice:
    """One Voice, spoken by Piper's own server: a separate program, because it is GPL (ADR 0001)."""

    def __init__(self, piper_python: Path, model: Path) -> None:
        config = read_json(model.with_name(model.name + ".json"))
        if not isinstance(config, dict):
            raise VoiceError(f"The Voice {model.stem} has no settings file")
        self.sample_rate = int(config["audio"]["sample_rate"])
        self._length_scale = float(config.get("inference", {}).get("length_scale", 1.0))
        self._url = f"http://127.0.0.1:{(port := _free_port())}"
        self._process = processes.start(
            [
                *(piper_python, "-m", "piper_tts.http_server"),
                *("--host", "127.0.0.1", "--port", str(port), "--model", model),
            ],
            cwd=model.parent,
        )
        try:
            self._wait_until_ready()
            # The first phrase is slow, so it is spent here.
            self.speak("1", 1.0)
        except VoiceError:
            self.close()
            raise

    def speak(self, text: str, speed: float) -> Samples:
        body = {
            "text": text,
            "length_scale": self._length_scale / speed,
            "sentence_silence": _SENTENCE_PAUSE,
        }
        request = urllib.request.Request(
            f"{self._url}/synthesize",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                wav = io.BytesIO(response.read())
        except OSError as error:
            raise VoiceError(f"Piper did not speak: {error}") from error
        with wave.open(wav) as sound:
            return np.frombuffer(sound.readframes(sound.getnframes()), dtype=np.int16)

    def close(self) -> None:
        processes.stop(self._process)

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + _START_SECONDS
        while time.monotonic() < deadline and self._process.poll() is None:
            try:
                with urllib.request.urlopen(f"{self._url}/health", timeout=1):
                    return
            except OSError:
                time.sleep(0.1)
        raise VoiceError("Piper did not start")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
