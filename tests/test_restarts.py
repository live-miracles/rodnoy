"""What happens around the start of ffmpeg and MediaMTX, with small Python programs instead."""

import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from threading import Thread
from typing import Any

import numpy as np
import pytest

from rodnoy import mediamtx, processes, sender
from rodnoy.mediamtx import MediaMtx
from rodnoy.sender import Sender
from rodnoy.source import SourceReader
from rodnoy.timeline import Block

READS_ALL = [sys.executable, "-c", "import sys; sys.stdin.buffer.read()"]
SAYS_NOTHING = [sys.executable, "-c", "import time; time.sleep(60)"]

type Start = Callable[..., subprocess.Popen[bytes]]


class Launcher:
    """Starts a stand-in, after failing as often as the test wants."""

    def __init__(self, start: Start, command: list[str]) -> None:
        self._start = start
        self._command = command
        self.failures_left = 0
        self.started: list[subprocess.Popen[bytes]] = []
        self.on_start: Callable[[], None] = lambda: None

    def __call__(self, command: object, **options: Any) -> subprocess.Popen[bytes]:
        if self.failures_left:
            self.failures_left -= 1
            raise OSError("could not be started")
        process = self._start(self._command, **options)
        self.started.append(process)
        self.on_start()
        return process


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def launch(monkeypatch: pytest.MonkeyPatch, command: list[str]) -> Launcher:
    launcher = Launcher(processes.start, command)
    monkeypatch.setattr(processes, "start", launcher)
    return launcher


def test_a_dub_is_sent_as_soon_as_ffmpeg_can_start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sender, "_RETRY_SECONDS", 0.01)
    launcher = launch(monkeypatch, READS_ALL)
    launcher.failures_left = 2

    sending = Sender(
        Path("ffmpeg"),
        "srt://",
        "ru",
        1000,
        tmp_path,
        lambda samples: Block(np.zeros(samples, dtype=np.int16), ""),
    )
    wait_until(lambda: sending.connected)
    sending.close()

    assert launcher.started[0].poll() is not None


def test_closing_while_ffmpeg_starts_does_not_wait_for_the_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launcher = launch(monkeypatch, SAYS_NOTHING)
    reader = SourceReader(Path("ffmpeg"), "srt://")
    launcher.on_start = reader.close

    reading = Thread(target=lambda: list(reader.windows()), daemon=True)
    reading.start()
    reading.join(10)

    assert not reading.is_alive()


def test_mediamtx_is_tried_again_until_it_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(mediamtx, "_RESTART_SECONDS", 0.01)
    says_ready = "import time; print('[SRT] started', flush=True); time.sleep(60)"
    launcher = launch(monkeypatch, [sys.executable, "-c", says_ready])
    server = MediaMtx(Path("mediamtx"), tmp_path, 8890)

    launcher.failures_left = 2
    launcher.started[0].kill()
    wait_until(lambda: len(launcher.started) == 2)
    server.close()

    assert launcher.started[1].poll() is not None
