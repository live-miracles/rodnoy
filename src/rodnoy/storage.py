"""Reads and writes rodnoy's JSON files."""

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path

_log = logging.getLogger(__name__)


def read_json(path: Path) -> object:
    """The file's content, or None if there is no such file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    content: object = json.loads(text)
    return content


def set_aside_if_broken(path: Path, load: Callable[[Path], object]) -> bool:
    """Rename a file that `load` refuses with ValueError.

    So rodnoy can start, and nothing in the file is lost.
    """
    try:
        load(path)
    except ValueError:
        _log.exception("%s is damaged", path)
        path.replace(path.with_name(path.name + ".broken"))
        return True
    return False


def write_json(path: Path, content: object) -> None:
    """Replace the file in one step, so a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".new")
    with draft.open("w", encoding="utf-8") as file:
        file.write(json.dumps(content, ensure_ascii=False, indent=2))
        # On the disk before the old file goes, or a power cut could leave an empty one.
        file.flush()
        os.fsync(file.fileno())
    draft.replace(path)
