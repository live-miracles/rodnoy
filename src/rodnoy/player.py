"""Plays a file as the Source, to try rodnoy without a live feed."""

import subprocess
from pathlib import Path

from rodnoy import processes

_STOP_SECONDS = 5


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
