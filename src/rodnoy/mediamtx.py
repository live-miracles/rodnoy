"""Runs MediaMTX, the SRT server that receives the Source and offers the Dubs."""

import json
import logging
import socket
import subprocess
import time
from pathlib import Path
from threading import Event, Lock, Thread

from rodnoy import processes

SOURCE_PATH = "source"
_START_SECONDS = 10
_RESTART_SECONDS = 1

_log = logging.getLogger(__name__)


class MediaMtxError(Exception):
    """MediaMTX did not start."""


class MediaMtx:
    """Runs until closed: should it crash during a show, it is started again."""

    def __init__(self, program: Path, folder: Path, srt_port: int) -> None:
        self.srt_port = srt_port
        config = folder / "mediamtx.json"
        folder.mkdir(parents=True, exist_ok=True)
        # MediaMTX reads YAML, and every JSON file is also YAML.
        config.write_text(json.dumps(_config(srt_port)), encoding="utf-8")
        self._log_path = folder / "mediamtx.log"
        self._log = self._log_path.open("wb")
        self._command = [program, config]
        self._closed = Event()
        self._lock = Lock()
        self._process = self._start()
        try:
            self._wait_until_listening()
        except MediaMtxError:
            self.close()
            raise
        Thread(target=self._keep_running, name="mediamtx", daemon=True).start()

    def url(self, action: str, path: str) -> str:
        """The address for this PC's own programs; `action` is `read` or `publish`."""
        # ffmpeg gives the latency in microseconds. On one PC packets are hardly ever late.
        return f"srt://127.0.0.1:{self.srt_port}?streamid={action}:{path}&latency=50000"

    def close(self) -> None:
        self._closed.set()
        with self._lock:
            processes.stop(self._process)
            self._log.close()

    def _start(self) -> subprocess.Popen[bytes]:
        return processes.start(self._command, stdout=self._log, stderr=subprocess.STDOUT)

    def _keep_running(self) -> None:
        while True:
            self._process.wait()
            # The programs that read and publish connect again by themselves.
            if self._closed.wait(_RESTART_SECONDS):
                return
            with self._lock:
                if self._closed.is_set():
                    return
                try:
                    self._process = self._start()
                except OSError:
                    # The old process has still ended, so this tries again in a moment.
                    _log.exception("MediaMTX had stopped and could not be started again")
                else:
                    _log.warning("MediaMTX had stopped and was started again")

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
