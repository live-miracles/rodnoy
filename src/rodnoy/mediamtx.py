"""Runs MediaMTX, which receives the Source and offers the Dubs, over SRT and to the window."""

import json
import logging
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from threading import Event, Lock, Thread

from rodnoy import processes

SOURCE_PATH = "source"
_START_SECONDS = 10
_RESTART_SECONDS = 1
_ANSWER_SECONDS = 5

_log = logging.getLogger(__name__)


class MediaMtxError(Exception):
    """MediaMTX did not start or does not answer."""


class MediaMtx:
    """Runs until closed: should it crash during a show, it is started again."""

    def __init__(self, program: Path, ffmpeg: Path, folder: Path, srt_port: int) -> None:
        self.srt_port = srt_port
        self._listen_address = f"127.0.0.1:{_free_port(socket.SOCK_STREAM)}"
        self._api_address = f"127.0.0.1:{_free_port(socket.SOCK_STREAM)}"
        config = folder / "mediamtx.json"
        folder.mkdir(parents=True, exist_ok=True)
        # MediaMTX reads YAML, and every JSON file is also YAML.
        config.write_text(json.dumps(self._config(ffmpeg)), encoding="utf-8")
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

    def listen_url(self, path: str) -> str:
        """Where the window gets the sound of `path` over WebRTC."""
        return f"http://{self._listen_address}/listen-{path}/whep"

    def is_published(self, path: str) -> bool:
        """Whether something is sending to `path`."""
        try:
            with urllib.request.urlopen(
                f"http://{self._api_address}/v3/paths/get/{path}", timeout=_ANSWER_SECONDS
            ) as response:
                return bool(json.load(response)["online"])
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return False
            raise MediaMtxError(f"MediaMTX answered {error.code}") from error
        except (OSError, ValueError, KeyError) as error:
            raise MediaMtxError(f"MediaMTX does not answer: {error}") from error

    def _config(self, ffmpeg: Path) -> dict[str, object]:
        # Browsers do not play AAC over WebRTC, so they get a copy of the sound in Opus.
        # MediaMTX fills in the names after the dollar signs.
        copy_sound = (
            f'"{ffmpeg.as_posix()}" -nostdin -loglevel error -fflags nobuffer -flags low_delay '
            f'-analyzeduration 500000 -i "{self.url("read", "$G1")}" '
            "-vn -c:a libopus -ar 48000 -ac 2 -b:a 128k -application lowdelay "
            "-flush_packets 1 -muxdelay 0 -muxpreload 0 "
            f'-f mpegts "{self.url("publish", "$MTX_PATH")}"'
        )
        return {
            "logLevel": "info",
            "logDestinations": ["stdout"],
            "rtsp": False,
            "rtmp": False,
            "hls": False,
            "moq": False,
            # For rodnoy itself, to ask what is being sent.
            "api": True,
            "apiAddress": self._api_address,
            "srt": True,
            "srtAddress": f":{self.srt_port}",
            # For the window on this PC only.
            "webrtc": True,
            "webrtcAddress": self._listen_address,
            "webrtcLocalUDPAddress": f"127.0.0.1:{_free_port(socket.SOCK_DGRAM)}",
            "webrtcIPsFromInterfaces": False,
            "webrtcAdditionalHosts": ["127.0.0.1"],
            "paths": {
                "~^listen-(.+)$": {
                    # Runs only while someone listens.
                    "runOnDemand": copy_sound,
                    "runOnDemandRestart": True,
                    "runOnDemandCloseAfter": "1s",
                },
                "all_others": {},
            },
        }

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


def _free_port(kind: socket.SocketKind) -> int:
    """A port no program uses, so that listening never keeps MediaMTX from starting."""
    with socket.socket(socket.AF_INET, kind) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def local_address() -> str:
    """This PC's address on the network, for the vMix that reads the Dubs."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            # Sends nothing: connecting a UDP socket only picks the network card.
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return "127.0.0.1"
        return str(probe.getsockname()[0])
