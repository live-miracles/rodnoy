"""Sends a Dub to MediaMTX: its sound, and its text as a picture."""

import logging
import os
import subprocess
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from threading import Event, Thread

from rodnoy import processes
from rodnoy.timeline import Block

_BLOCKS_PER_SECOND = 25
_RETRY_SECONDS = 1
_FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
_WIDE = {"zh", "ja", "ko"}
_FONT_FILES = {
    "zh": ("msyh.ttc",),
    "ja": ("YuGothM.ttc", "msyh.ttc"),
    "ko": ("malgun.ttf",),
    "th": ("LeelawUI.ttf",),
    **dict.fromkeys(
        ("bn", "gu", "hi", "kn", "ml", "mr", "ne", "pa", "ta", "te"),
        ("Nirmala.ttc", "Nirmala.ttf"),
    ),
}

_log = logging.getLogger(__name__)


class Sender:
    """Reads the Dub block by block in real time, on its own thread, until closed."""

    def __init__(
        self,
        ffmpeg: Path,
        url: str,
        language: str,
        sample_rate: int,
        folder: Path,
        read: Callable[[int], Block],
    ) -> None:
        self._language = language
        self._block_samples = sample_rate // _BLOCKS_PER_SECOND
        self._folder = folder
        self._text_file = folder / f"dub-{language}.txt"
        self._shown: str | None = None
        # Gives the next block, of this many samples.
        self._read = read
        self._command = _command(ffmpeg, url, language, self._text_file.name, sample_rate)
        self._closed = Event()
        self._process: subprocess.Popen[bytes] | None = None
        self.connected = False
        folder.mkdir(parents=True, exist_ok=True)
        self._show("")
        self._thread = Thread(target=self._run, name=f"send {language}", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._closed.set()
        if self._process:
            # First, or the thread could wait for ever to hand sound to an ffmpeg that hangs.
            self._process.kill()
        self._thread.join()

    def _run(self) -> None:
        while not self._closed.is_set():
            try:
                self._send()
            except OSError as error:
                # ffmpeg could not start or has ended, for example because MediaMTX is gone.
                _log.warning("Sending %s broke off: %s", self._language, error)
                self.connected = False
                self._closed.wait(_RETRY_SECONDS)
        self.connected = False

    def _send(self) -> None:
        self._process = process = processes.start(
            self._command, stdin=subprocess.PIPE, cwd=self._folder
        )
        assert process.stdin
        started = time.monotonic()
        sent = 0
        try:
            while not self._closed.is_set():
                block = self._read(self._block_samples)
                self._show(block.text)
                process.stdin.write(block.audio.tobytes())
                process.stdin.flush()
                sent += 1
                # A second of sound has gone through, so ffmpeg has reached MediaMTX.
                self.connected = sent > _BLOCKS_PER_SECOND
                self._closed.wait(max(0.0, started + sent / _BLOCKS_PER_SECOND - time.monotonic()))
        finally:
            process.kill()
            process.wait()

    def _show(self, text: str) -> None:
        if text == self._shown:
            return
        draft = self._text_file.with_suffix(".new")
        draft.write_text(_lines(text, self._language), encoding="utf-8", newline="\n")
        try:
            draft.replace(self._text_file)
        except PermissionError:
            # ffmpeg is reading the file right now; the next block tries again.
            return
        self._shown = text


def _lines(text: str, language: str) -> str:
    # drawtext needs something in the file.
    return textwrap.fill(text, width=19 if language in _WIDE else 38) or " "


def _command(
    ffmpeg: Path, url: str, language: str, text_file: str, sample_rate: int
) -> list[str | Path]:
    names = _FONT_FILES.get(language, ("segoeui.ttf",))
    font = next((_FONTS / name for name in names if (_FONTS / name).exists()), _FONTS / "arial.ttf")
    # A colon separates the filter's options, so the one after the drive letter is escaped.
    font_option = font.as_posix().replace(":", r"\:")
    picture = (
        f"drawtext=fontfile='{font_option}':textfile={text_file}:reload=1:expansion=none"
        ":fontcolor=white:fontsize=30:line_spacing=6:text_align=C:x=(w-tw)/2:y=(h-th)/2"
    )
    return [
        *(ffmpeg, "-nostdin", "-loglevel", "error"),
        *("-probesize", "32", "-analyzeduration", "0"),
        *("-f", "s16le", "-ar", str(sample_rate), "-ac", "1", "-i", "pipe:0"),
        *("-re", "-f", "lavfi", "-i", "color=black:size=640x360:rate=2"),
        *("-map", "1:v", "-vf", picture),
        *("-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency"),
        *("-g", "2", "-pix_fmt", "yuv420p", "-threads:v", "1"),
        *("-map", "0:a", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"),
        # Send sound at once instead of holding it for the next picture, half a second away.
        *("-max_interleave_delta", "20000", "-muxdelay", "0", "-muxpreload", "0"),
        *("-flush_packets", "1", "-f", "mpegts", url),
    ]
