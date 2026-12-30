import re
from collections.abc import Iterator
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import override
from zipfile import ZipFile

import pytest

from rodnoy.download import DownloadError, download, unpack

CONTENT = bytes(range(256)) * 4000
CHECKSUM = sha256(CONTENT).hexdigest()


class Site:
    """Serves CONTENT, and can break off after a number of bytes."""

    def __init__(self) -> None:
        self.breaks_after: int | None = None
        self.supports_ranges = True
        self.ranges: list[str | None] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                wanted = self.headers["Range"]
                site.ranges.append(wanted)
                match = re.fullmatch(r"bytes=(\d+)-", wanted or "")
                start = int(match.group(1)) if match and site.supports_ranges else 0
                body = CONTENT[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[: site.breaks_after])

            @override
            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/file"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


@pytest.fixture
def site() -> Iterator[Site]:
    site = Site()
    yield site
    site.server.shutdown()
    site.server.server_close()


def ignore(received: int) -> None:
    pass


def test_a_file_is_downloaded_with_its_progress(site: Site, tmp_path: Path) -> None:
    progress: list[int] = []

    download(site.url, CHECKSUM, tmp_path / "new" / "file", progress.append)

    assert (tmp_path / "new" / "file").read_bytes() == CONTENT
    assert progress == sorted(progress)
    assert progress[-1] == 1_024_000


def test_a_broken_download_goes_on_where_it_stopped(site: Site, tmp_path: Path) -> None:
    site.breaks_after = 300_000
    with pytest.raises(DownloadError):
        download(site.url, CHECKSUM, tmp_path / "file", ignore)
    assert not (tmp_path / "file").exists()

    site.breaks_after = None
    download(site.url, CHECKSUM, tmp_path / "file", ignore)

    assert (tmp_path / "file").read_bytes() == CONTENT
    assert site.ranges == [None, "bytes=300000-"]


def test_a_site_that_cannot_resume_starts_again(site: Site, tmp_path: Path) -> None:
    site.breaks_after = 300_000
    with pytest.raises(DownloadError):
        download(site.url, CHECKSUM, tmp_path / "file", ignore)

    site.breaks_after = None
    site.supports_ranges = False
    download(site.url, CHECKSUM, tmp_path / "file", ignore)

    assert (tmp_path / "file").read_bytes() == CONTENT


def test_a_file_with_another_checksum_is_refused_and_not_kept(site: Site, tmp_path: Path) -> None:
    with pytest.raises(DownloadError, match="checksum"):
        download(site.url, "0" * 64, tmp_path / "file", ignore)

    assert list(tmp_path.iterdir()) == []


def test_a_file_that_is_already_there_is_not_downloaded(site: Site, tmp_path: Path) -> None:
    (tmp_path / "file").write_bytes(CONTENT)

    download(site.url, CHECKSUM, tmp_path / "file", ignore)

    assert site.ranges == []


def test_a_file_that_is_no_longer_the_pinned_one_is_replaced(site: Site, tmp_path: Path) -> None:
    (tmp_path / "file").write_bytes(b"an older version")

    download(site.url, CHECKSUM, tmp_path / "file", ignore)

    assert (tmp_path / "file").read_bytes() == CONTENT


def test_an_unreachable_site_is_reported(tmp_path: Path) -> None:
    with pytest.raises(DownloadError):
        download("http://127.0.0.1:9/file", CHECKSUM, tmp_path / "file", ignore)


def test_a_zip_is_unpacked_without_its_outer_folder(tmp_path: Path) -> None:
    archive = tmp_path / "tool.zip"
    with ZipFile(archive, "w") as file:
        file.writestr("tool-1.0/bin/tool.exe", "program")
        file.writestr("tool-1.0/README", "text")

    unpack(archive, tmp_path / "tool")

    assert (tmp_path / "tool" / "bin" / "tool.exe").read_text() == "program"
    assert not archive.exists()


def test_a_flat_zip_is_unpacked_as_it_is(tmp_path: Path) -> None:
    archive = tmp_path / "tool.zip"
    with ZipFile(archive, "w") as file:
        file.writestr("tool.exe", "program")
        file.writestr("LICENSE", "text")

    unpack(archive, tmp_path / "tool")

    assert (tmp_path / "tool" / "tool.exe").read_text() == "program"
