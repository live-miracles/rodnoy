"""Downloads files whose checksum is pinned, and goes on with broken downloads."""

import http.client
import shutil
import urllib.error
import urllib.request
from collections.abc import Callable
from hashlib import file_digest
from pathlib import Path
from zipfile import ZipFile

_CHUNK = 256 * 1024
_TIMEOUT = 30


class DownloadError(Exception):
    """The file could not be downloaded, or is not the pinned one."""


def download(url: str, sha256: str, target: Path, on_progress: Callable[[int], None]) -> None:
    """Download to `target` unless it is there, reporting the number of bytes received so far.

    What a broken download received is kept beside the target, and the next call goes on from
    there. The target itself only ever appears complete and with the right checksum.
    """
    if has_checksum(target, sha256):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        _receive(url, part, on_progress)
    except urllib.error.HTTPError as error:
        # 416: everything had already arrived, but was not checked yet.
        if error.code != 416:
            raise DownloadError(f"{target.name}: the site answered {error.code}") from error
    except (OSError, http.client.HTTPException) as error:
        raise DownloadError(f"{target.name}: the download broke off ({error})") from error
    if not has_checksum(part, sha256):
        part.unlink()
        raise DownloadError(f"{target.name}: the checksum is wrong, so it was thrown away")
    part.replace(target)


def has_checksum(file: Path, sha256: str) -> bool:
    """Whether the file is there and is the pinned one."""
    if not file.exists():
        return False
    with file.open("rb") as content:
        return file_digest(content, "sha256").hexdigest() == sha256


def _receive(url: str, part: Path, on_progress: Callable[[int], None]) -> None:
    received = part.stat().st_size if part.exists() else 0
    request = urllib.request.Request(url, headers={"User-Agent": "rodnoy"})
    if received:
        request.add_header("Range", f"bytes={received}-")
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
        if response.status != 206:
            # The site sends the whole file again.
            received = 0
        expected = received + int(response.headers.get("Content-Length", 0))
        with part.open("ab" if received else "wb") as file:
            while chunk := response.read(_CHUNK):
                file.write(chunk)
                received += len(chunk)
                on_progress(received)
    if received < expected:
        raise ConnectionError("not everything arrived")


def unpack(archive: Path, folder: Path) -> None:
    """Unpack a zip into `folder`, which appears only once complete, and delete the zip.

    An outer folder that holds everything in the zip is left out.
    """
    draft = folder.with_name(folder.name + ".new")
    shutil.rmtree(draft, ignore_errors=True)
    with ZipFile(archive) as file:
        file.extractall(draft)
    inside = list(draft.iterdir())
    content = inside[0] if len(inside) == 1 and inside[0].is_dir() else draft
    content.replace(folder)
    shutil.rmtree(draft, ignore_errors=True)
    archive.unlink()
