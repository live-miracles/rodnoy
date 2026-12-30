"""What happens around the start of ffmpeg and MediaMTX, with small Python programs instead."""

import json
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
from rodnoy.player import FilePlayer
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
    server = MediaMtx(Path("mediamtx"), Path("ffmpeg"), tmp_path, 8890)

    launcher.failures_left = 2
    launcher.started[0].kill()
    wait_until(lambda: len(launcher.started) == 2)
    server.close()

    assert launcher.started[1].poll() is not None


def test_listening_is_only_possible_on_this_pc(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    says_ready = "import time; print('[SRT] started', flush=True); time.sleep(60)"
    launch(monkeypatch, [sys.executable, "-c", says_ready])
    server = MediaMtx(Path("mediamtx"), Path("ffmpeg"), tmp_path, 8890)
    server.close()

    config = json.loads((tmp_path / "mediamtx.json").read_text(encoding="utf-8"))
    assert server.listen_url("ru") == f"http://{config['webrtcAddress']}/listen-ru/whep"
    assert config["webrtcAddress"].startswith("127.0.0.1:")
    assert config["webrtcLocalUDPAddress"].startswith("127.0.0.1:")


def test_a_file_that_stops_by_itself_says_why(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fails = "import sys; sys.exit('No such file')"
    launch(monkeypatch, [sys.executable, "-c", fails])
    playing = FilePlayer(Path("ffmpeg"), tmp_path / "talk.wav", "srt://", tmp_path / "player.log")

    wait_until(lambda: not playing.playing)

    assert playing.error == "The file stopped playing: No such file"


def test_a_played_file_is_asked_to_quit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    quits = "import sys; sys.exit(0 if sys.stdin.buffer.read(1) == b'q' else 1)"
    launcher = launch(monkeypatch, [sys.executable, "-c", quits])
    playing = FilePlayer(Path("ffmpeg"), tmp_path / "talk.wav", "srt://", tmp_path / "player.log")

    playing.close()

    assert launcher.started[0].returncode == 0
    assert playing.error == ""


def test_a_file_cut_off_by_a_live_source_says_so_plainly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # What ffmpeg wrote when another sender took its place in MediaMTX.
    wrote = (
        "[out#0/mpegts @ 000002a3fe2103c0] Error muxing a packet\n"
        "[out#0/mpegts @ 000002a3fe2103c0] Error closing file: I/O error"
    )
    launch(monkeypatch, [sys.executable, "-c", f"import sys; sys.exit({wrote!r})"])
    playing = FilePlayer(Path("ffmpeg"), tmp_path / "talk.wav", "srt://", tmp_path / "player.log")

    wait_until(lambda: not playing.playing)

    assert playing.error == "The file was cut off, most likely by a live Source connecting"
