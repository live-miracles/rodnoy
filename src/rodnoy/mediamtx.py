"""Runs MediaMTX, the SRT server that receives the Source and offers the Dubs."""

import json
import socket
import subprocess
import time
from pathlib import Path

from rodnoy import processes

SOURCE_PATH = "source"
_START_SECONDS = 10


class MediaMtxError(Exception):
    """MediaMTX did not start."""


class MediaMtx:
    def __init__(self, program: Path, folder: Path, srt_port: int) -> None:
        self.srt_port = srt_port
        config = folder / "mediamtx.json"
        folder.mkdir(parents=True, exist_ok=True)
        # MediaMTX reads YAML, and every JSON file is also YAML.
        config.write_text(json.dumps(_config(srt_port)), encoding="utf-8")
        self._log_path = folder / "mediamtx.log"
        self._log = self._log_path.open("wb")
        self._process = processes.start(
            [program, config], stdout=self._log, stderr=subprocess.STDOUT
        )
        try:
            self._wait_until_listening()
        except MediaMtxError:
            self.close()
            raise

    def url(self, action: str, path: str) -> str:
        """The address for this PC's own programs; `action` is `read` or `publish`."""
        # ffmpeg gives the latency in microseconds. On one PC packets are hardly ever late.
        return f"srt://127.0.0.1:{self.srt_port}?streamid={action}:{path}&latency=50000"

    def close(self) -> None:
        processes.stop(self._process)
        self._log.close()

    def _wait_until_listening(self) -> None:
        deadline = time.monotonic() + _START_SECONDS
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                break
            if b"[SRT] started" in self._log_path.read_bytes():
                return
            time.sleep(0.05)
        lines = self._log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        raise MediaMtxError(f"MediaMTX did not start: {lines[-1] if lines else 'no output'}")


def _config(srt_port: int) -> dict[str, object]:
    return {
        "logLevel": "info",
        "logDestinations": ["stdout"],
        "rtsp": False,
        "rtmp": False,
        "hls": False,
        "webrtc": False,
        "moq": False,
        "srt": True,
        "srtAddress": f":{srt_port}",
        "paths": {"all_others": {}},
    }


def local_address() -> str:
    """This PC's address on the network, for the vMix that reads the Dubs."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # Sends nothing: connecting a UDP socket only picks the network card.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return "127.0.0.1"
        return str(probe.getsockname()[0])
