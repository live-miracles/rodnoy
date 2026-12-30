"""Finds, downloads and installs new releases, each step only when the Operator asks for it."""

import json
import logging
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Lock, Thread
from typing import Any

from rodnoy.download import DownloadError, download

LATEST_RELEASE = "https://api.github.com/repos/live-miracles/rodnoy/releases/latest"
_CHECK_SECONDS = 10

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Release:
    version: str
    url: str
    size: int
    sha256: str


class Updater:
    """Its methods may be called from any thread. A refused action raises ValueError."""

    def __init__(
        self,
        version: str,
        feed: str,
        folder: Path,
        all_stopped: Callable[[], bool],
        run_installer: Callable[[Path], None],
    ) -> None:
        self._version = version
        self._feed = feed
        self._folder = folder
        self._all_stopped = all_stopped
        self._run_installer = run_installer
        self._lock = Lock()
        self._release: _Release | None = None
        self._status = "none"
        self._received = 0
        self._error = ""

    def state(self) -> dict[str, Any]:
        all_stopped = self._all_stopped()
        with self._lock:
            release = self._release
            return {
                "status": self._status,
                "version": release.version if release else "",
                "received": self._received,
                "total": release.size if release else 0,
                "error": self._error,
                "allowed": self._status in ("available", "downloaded") and all_stopped,
            }

    def check(self) -> None:
        """Look for a newer release. Without internet, rodnoy just goes on without one."""
        try:
            request = urllib.request.Request(self._feed, headers={"User-Agent": "rodnoy"})
            with urllib.request.urlopen(request, timeout=_CHECK_SECONDS) as response:
                release = _read_release(json.load(response))
        except (OSError, ValueError, KeyError, StopIteration) as error:
            _log.info("No update found: %r", error)
            return
        if _numbers(release.version) > _numbers(self._version):
            with self._lock:
                self._release, self._status = release, "available"

    def download(self) -> None:
        with self._lock:
            release = self._release
            if release is None or self._status != "available":
                return
            if not self._all_stopped():
                raise ValueError("Stop every Dub before downloading the update")
            self._status, self._received, self._error = "downloading", 0, ""
        Thread(target=self._download, args=(release,), daemon=True).start()

    def install(self) -> None:
        """Hand over to the installer, which waits for rodnoy to end and starts it again."""
        with self._lock:
            if self._release is None or self._status != "downloaded":
                raise ValueError("The update is not downloaded yet")
            if not self._all_stopped():
                raise ValueError("Stop every Dub before installing the update")
            installer = self._installer(self._release)
        self._run_installer(installer)

    def _download(self, release: _Release) -> None:
        status, error = "downloaded", ""
        try:
            download(release.url, release.sha256, self._installer(release), self._show_progress)
        except (DownloadError, OSError) as failure:
            _log.exception("Could not download the update")
            status, error = "available", str(failure)
        with self._lock:
            self._status, self._error = status, error

    def _show_progress(self, received: int) -> None:
        if not self._all_stopped():
            # ADR 0002. What has arrived is kept, and the next download goes on from there.
            raise DownloadError("The download stopped because a Dub started")
        self._received = received

    def _installer(self, release: _Release) -> Path:
        return self._folder / f"rodnoy-setup-{release.version}.exe"


def _read_release(latest: dict[str, Any]) -> _Release:
    version = str(latest["tag_name"]).removeprefix("v")
    # Used in a file name, so nothing but numbers and dots may pass.
    _numbers(version)
    name = f"rodnoy-setup-{version}.exe"
    asset = next(asset for asset in latest["assets"] if asset["name"] == name)
    return _Release(
        version=version,
        url=asset["browser_download_url"],
        size=asset["size"],
        sha256=asset["digest"].removeprefix("sha256:"),
    )


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(number) for number in version.split("."))
