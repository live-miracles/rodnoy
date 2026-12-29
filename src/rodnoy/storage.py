"""Reads and writes rodnoy's JSON files."""

import json
from pathlib import Path


def read_json(path: Path) -> object:
    """The file's content, or None if there is no such file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    content: object = json.loads(text)
    return content


def write_json(path: Path, content: object) -> None:
    """Replace the file in one step, so a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".new")
    draft.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    draft.replace(path)
