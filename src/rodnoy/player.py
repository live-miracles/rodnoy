"""Plays a file as the Source, to try rodnoy without a live feed."""

import subprocess
from pathlib import Path

from rodnoy import processes

_STOP_SECONDS = 5
# Reading a Source that is there takes a second or two; one that is not there fails at once.
_PROBE_SECONDS = 10


def is_published(ffmpeg: Path, url: str) -> bool:
    """Whether something is sending to the address `url` reads."""
    process = processes.start(
        [
            *(ffmpeg, "-nostdin", "-loglevel", "quiet", "-analyzeduration", "500000"),
            *("-i", url, "-t", "0.1", "-map", "0", "-c", "copy", "-f", "null", "-"),
        ]
    )
    try:
        return process.wait(_PROBE_SECONDS) == 0
    except subprocess.TimeoutExpired:
        # Something answers, so better not to send over it.
        return True
    finally:
        processes.stop(process)


class FilePlayer:
    """Sends a file's sound to `url` at the speed it plays, over and over, until closed."""

    def __init__(self, ffmpeg: Path, file: Path, url: str, log: Path) -> None:
        self._log_path = log
        self._closed = False
        command = [
            *(ffmpeg, "-loglevel", "error", "-re", "-stream_loop", "-1", "-i", file),
            *("-vn", "-ac", "1", "-ar", "48000", "-c:a", "aac", "-f", "mpegts", url),
        ]
        with log.open("wb") as output:
            self._process = processes.start(command, stdin=subprocess.PIPE, stderr=output)

    @property
    def playing(self) -> bool:
        return self._process.poll() is None

    @property
    def error(self) -> str:
        """Why it stopped by itself, as when the file has no sound or a live Source took over."""
        if self._closed or self.playing:
            return ""
        text = self._log_path.read_text(encoding="utf-8", errors="replace")
        if "Error muxing a packet" in text:
            # The file was read well but could no longer be sent.
            return "The file was cut off, most likely by a live Source connecting"
        lines = text.splitlines()
        return f"The file stopped playing: {lines[-1] if lines else 'no reason given'}"

    def close(self) -> None:
        self._closed = True
        process = self._process
        assert process.stdin
        try:
            # Asked to quit, ffmpeg closes the SRT connection. Ended by force it would not,
            # and the file would count as the Source for ten more seconds.
            process.stdin.write(b"q")
            process.stdin.close()
            process.wait(_STOP_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            pass
        processes.stop(process)
