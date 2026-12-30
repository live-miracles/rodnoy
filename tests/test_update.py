import json
import time
from collections.abc import Callable, Iterator
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from typing import Any, override

import pytest

from rodnoy.update import Updater

INSTALLER = b"installer" * 1000


class FakeGitHub:
    """Serves one latest release with its installer."""

    def __init__(self) -> None:
        self.version = "1.10.0"
        self.checksum = sha256(INSTALLER).hexdigest()
        self.downloads = 0
        self.may_send = Event()
        self.may_send.set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                if self.path == "/latest":
                    self.wfile.write(json.dumps(fake.release()).encode())
                else:
                    fake.downloads += 1
                    fake.may_send.wait(5)
                    self.wfile.write(INSTALLER)

            @override
            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def release(self) -> dict[str, Any]:
        name = f"rodnoy-setup-{self.version}.exe"
        return {
            "tag_name": f"v{self.version}",
            "assets": [
                {"name": "notes.txt", "browser_download_url": f"{self.url}/notes.txt"},
                {
                    "name": name,
                    "size": len(INSTALLER),
                    "digest": f"sha256:{self.checksum}",
                    "browser_download_url": f"{self.url}/{name}",
                },
            ],
        }


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


class Pc:
    """The PC the update is installed on."""

    def __init__(self) -> None:
        self.dubs_run = False
        self.installed: list[Path] = []


@pytest.fixture
def pc() -> Pc:
    return Pc()


def updater(github: FakeGitHub, pc: Pc, folder: Path, version: str = "1.9.0") -> Updater:
    return Updater(
        version, f"{github.url}/latest", folder, lambda: not pc.dubs_run, pc.installed.append
    )


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def downloaded(github: FakeGitHub, pc: Pc, folder: Path) -> Updater:
    update = updater(github, pc, folder)
    update.check()
    update.download()
    wait_until(lambda: update.state()["status"] == "downloaded")
    return update


def test_a_newer_release_is_offered_but_not_downloaded(
    github: FakeGitHub, pc: Pc, tmp_path: Path
) -> None:
    update = updater(github, pc, tmp_path)

    update.check()

    assert update.state()["status"] == "available"
    assert update.state()["version"] == "1.10.0"
    assert github.downloads == 0


@pytest.mark.parametrize("version", ["1.10.0", "1.11.0", "2.0.0"])
def test_the_same_or_an_older_release_is_not_offered(
    github: FakeGitHub, pc: Pc, tmp_path: Path, version: str
) -> None:
    update = updater(github, pc, tmp_path, version)

    update.check()

    assert update.state()["status"] == "none"


def test_no_internet_offers_nothing(pc: Pc, tmp_path: Path) -> None:
    update = Updater("1.0.0", "http://127.0.0.1:9/latest", tmp_path, lambda: True, print)

    update.check()

    assert update.state()["status"] == "none"


def test_a_downloaded_update_waits_for_the_operator(
    github: FakeGitHub, pc: Pc, tmp_path: Path
) -> None:
    downloaded(github, pc, tmp_path)

    assert pc.installed == []


def test_the_operator_installs_the_update(github: FakeGitHub, pc: Pc, tmp_path: Path) -> None:
    downloaded(github, pc, tmp_path).install()

    [installer] = pc.installed
    assert installer.read_bytes() == INSTALLER


def test_an_update_is_never_installed_while_a_dub_runs(
    github: FakeGitHub, pc: Pc, tmp_path: Path
) -> None:
    update = downloaded(github, pc, tmp_path)
    pc.dubs_run = True

    assert not update.state()["allowed"]
    with pytest.raises(ValueError, match="Stop every Dub"):
        update.install()
    assert pc.installed == []

    pc.dubs_run = False
    assert update.state()["allowed"]


def test_a_tampered_installer_is_refused(github: FakeGitHub, pc: Pc, tmp_path: Path) -> None:
    github.checksum = "0" * 64
    update = updater(github, pc, tmp_path)
    update.check()

    update.download()

    wait_until(lambda: "checksum" in update.state()["error"])
    assert update.state()["status"] == "available"
    with pytest.raises(ValueError):
        update.install()


def test_an_update_is_never_downloaded_while_a_dub_runs(
    github: FakeGitHub, pc: Pc, tmp_path: Path
) -> None:
    update = updater(github, pc, tmp_path)
    update.check()
    pc.dubs_run = True

    with pytest.raises(ValueError, match="Stop every Dub"):
        update.download()
    assert github.downloads == 0


def test_a_dub_that_starts_stops_the_download(github: FakeGitHub, pc: Pc, tmp_path: Path) -> None:
    update = updater(github, pc, tmp_path)
    update.check()
    github.may_send.clear()
    update.download()
    wait_until(lambda: github.downloads == 1)

    pc.dubs_run = True
    github.may_send.set()
    wait_until(lambda: "Dub" in update.state()["error"])
    assert update.state()["status"] == "available"

    pc.dubs_run = False
    update.download()
    wait_until(lambda: update.state()["status"] == "downloaded")
