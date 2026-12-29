"""The parts rodnoy downloads on first run, each pinned to one version (ADR 0002)."""

import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from threading import Event, Thread

from rodnoy import paths, processes
from rodnoy.download import DownloadError, download, unpack
from rodnoy.setup import Part

# The folder with the lock files: the installed app's, or the repository.
_PROJECT = Path(__file__).parents[2]
_WHISPER = (
    "https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/resolve/"
    f"{paths.WHISPER_REVISION}"
)
# The model comes last: with it, the folder is complete.
_WHISPER_FILES = {
    "config.json": "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e",
    "preprocessor_config.json": "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711",
    "tokenizer.json": "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd",
    "vocabulary.json": "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1",
    "model.bin": "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da",
}


def all_parts() -> list[Part]:
    return [
        Part(
            "Speech recognition (Whisper)",
            1_617_884_929,
            (paths.WHISPER / "model.bin").exists,
            _install_whisper,
        ),
        _packages(
            "NVIDIA CUDA and Python packages",
            2_200_000_000,
            _PROJECT,
            {},
            ("--no-dev", "--no-install-project", "--extra", "models"),
        ),
        _packages(
            "Speech synthesis (Piper)",
            150_000_000,
            _PROJECT / "piper",
            {
                "UV_PROJECT_ENVIRONMENT": str(paths.PIPER_FOLDER),
                # Its own, because the progress of each download is read from its cache.
                "UV_CACHE_DIR": str(paths.HOME / "cache-piper"),
            },
            (),
        ),
        _zip(
            "ffmpeg",
            119_467_219,
            f"https://github.com/GyanD/codexffmpeg/releases/download/{paths.FFMPEG_VERSION}/"
            f"ffmpeg-{paths.FFMPEG_VERSION}-essentials_build.zip",
            "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
            paths.FFMPEG_FOLDER,
        ),
        _zip(
            "MediaMTX",
            29_579_880,
            "https://github.com/bluenviron/mediamtx/releases/download/"
            f"v{paths.MEDIAMTX_VERSION}/mediamtx_v{paths.MEDIAMTX_VERSION}_windows_amd64.zip",
            "4bd2a2d5347c9644faa1479aacfb6bd7d376870f4b27a60de829ac8d3c5a1534",
            paths.MEDIAMTX_FOLDER,
        ),
    ]


def _install_whisper(on_progress: Callable[[int], None]) -> None:
    for name, checksum in _WHISPER_FILES.items():
        download(f"{_WHISPER}/{name}", checksum, paths.WHISPER / name, on_progress)


def _zip(name: str, size: int, url: str, sha256: str, folder: Path) -> Part:
    def install(on_progress: Callable[[int], None]) -> None:
        archive = folder.with_name(folder.name + ".zip")
        download(url, sha256, archive, on_progress)
        unpack(archive, folder)

    return Part(name, size, folder.exists, install)


def _packages(
    name: str, size: int, project: Path, environment: Mapping[str, str], options: tuple[str, ...]
) -> Part:
    """Python packages that uv installs from a lock file. `size` is about what they take up."""
    uv = os.environ.get("RODNOY_UV") or shutil.which("uv") or "uv"
    # --inexact leaves alone what is installed besides, such as the development tools.
    command = [uv, "sync", "--frozen", "--inexact", "--project", project, *options]
    variables = {**os.environ, **environment}
    cache = Path(variables.get("UV_CACHE_DIR", paths.HOME / "cache"))

    def is_ready() -> bool:
        # On a PC set up by copying another one's folder, they are still in uv's cache, and are
        # put in place from there.
        return any(
            processes.start([*command, option], env=variables).wait() == 0
            for option in ("--check", "--offline")
        )

    def install(on_progress: Callable[[int], None]) -> None:
        with (paths.HOME / f"uv-{project.name}.log").open("w+b") as log:
            process = processes.start(command, stderr=log, env=variables)
            finished = Event()
            Thread(
                target=_watch_cache, args=(finished, cache, size, on_progress), daemon=True
            ).start()
            failed = process.wait() != 0
            finished.set()
            if failed:
                log.seek(0)
                lines = log.read().decode(errors="replace").strip().splitlines()
                raise DownloadError(lines[-1].strip() if lines else "uv could not install them")

    return Part(name, size, is_ready, install)


def _watch_cache(
    finished: Event, cache: Path, size: int, on_progress: Callable[[int], None]
) -> None:
    """uv reports no progress to a program, so follow how its cache grows on the disk."""
    start = _size_of(cache)
    while not finished.wait(1):
        on_progress(min(_size_of(cache) - start, size))


def _size_of(folder: Path) -> int:
    total = 0
    for parent, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.stat(os.path.join(parent, name)).st_size  # noqa: PTH116, PTH118
            except OSError:
                # uv has just moved or deleted it.
                continue
    return total
