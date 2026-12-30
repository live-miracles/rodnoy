"""Reads the Source's sound."""

import subprocess
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import numpy as np

from rodnoy import processes
from rodnoy.phrases import SAMPLE_RATE, WINDOW, Audio

_RETRY_SECONDS = 1
_WINDOW_BYTES = WINDOW * 4


class SourceReader:
    """Reads the Source as 16 kHz mono sound, and waits for it whenever it is not there."""

    def __init__(self, ffmpeg: Path, url: str) -> None:
        self._command = [
            *(ffmpeg, "-nostdin", "-loglevel", "error"),
            *("-fflags", "nobuffer", "-flags", "low_delay", "-analyzeduration", "500000"),
            *("-i", url, "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE)),
            *("-f", "f32le", "-flush_packets", "1", "pipe:1"),
        ]
        self._closed = Event()
        self._process: subprocess.Popen[bytes] | None = None
        self.connected = False

    def windows(self) -> Iterator[Audio]:
        """Each window of sound as it arrives, until `close` is called."""
        while not self._closed.is_set():
            yield from self._read_once()
            if self.connected:
                self.connected = False
                # A second of silence, so the phrase the Source broke off in ends.
                for _ in range(SAMPLE_RATE // WINDOW):
                    yield np.zeros(WINDOW, dtype=np.float32)
            self._closed.wait(_RETRY_SECONDS)

    def close(self) -> None:
        self._closed.set()
        if self._process:
            self._process.kill()

    def _read_once(self) -> Iterator[Audio]:
        self._process = process = processes.start(self._command, stdout=subprocess.PIPE)
        assert process.stdout
        try:
            # Asked before each read: `close` may have come while this ffmpeg started, too early
            # to end it, and a read would then wait for the Source.
            while (
                not self._closed.is_set()
                and len(data := process.stdout.read(_WINDOW_BYTES)) == _WINDOW_BYTES
            ):
                self.connected = True
                yield np.frombuffer(data, dtype=np.float32)
        finally:
            processes.stop(process)
