"""The Voices rodnoy offers, and the ones already downloaded."""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

from rodnoy.download import has_checksum


class Download(Protocol):
    def __call__(
        self, url: str, sha256: str, target: Path, on_progress: Callable[[int], None], /
    ) -> None: ...


class VoiceStore:
    def __init__(self, folder: Path, catalogue: Mapping[str, Any], download: Download) -> None:
        self._folder = folder
        self._base = str(catalogue["base"])
        self._voices: dict[str, dict[str, Any]] = {
            voice["key"]: voice for voice in catalogue["voices"]
        }
        self._download = download
        # By checksum, so a Voice that a new release pins anew is downloaded again (ADR 0002).
        # Looked up only once, because that reads the whole files.
        self._installed = {key for key in self._voices if self._is_pinned(key)}

    def all(self) -> list[dict[str, Any]]:
        """Every Voice, for the Languages screen."""
        shown = ("key", "language", "region", "name", "quality", "gender", "licence", "size")
        return [
            {name: voice[name] for name in (*shown, "non_commercial")}
            | {
                "sample": self._url(voice["sample"]),
                "card": self._card(voice["model"]),
                "installed": self.is_installed(key),
            }
            for key, voice in self._voices.items()
        ]

    def __contains__(self, key: str) -> bool:
        return key in self._voices

    def is_installed(self, key: str) -> bool:
        return key in self._installed

    def language_of(self, key: str) -> str | None:
        return str(self._voices[key]["language"]) if key in self._voices else None

    def size_of(self, key: str) -> int:
        return int(self._voices[key]["size"])

    def download(self, key: str, on_progress: Callable[[int], None]) -> None:
        voice = self._voices[key]
        model = self._model(key)
        url = self._url(voice["model"])
        self._download(f"{url}.json", voice["settings_sha256"], _settings_of(model), lambda _: None)
        self._download(url, voice["model_sha256"], model, on_progress)
        self._installed.add(key)

    def uninstall(self, key: str) -> None:
        model = self._model(key)
        self._installed.discard(key)
        model.unlink(missing_ok=True)
        _settings_of(model).unlink(missing_ok=True)

    def _is_pinned(self, key: str) -> bool:
        voice, model = self._voices[key], self._model(key)
        return has_checksum(_settings_of(model), voice["settings_sha256"]) and has_checksum(
            model, voice["model_sha256"]
        )

    def _model(self, key: str) -> Path:
        return self._folder / f"{key}.onnx"

    def _card(self, model: str) -> str:
        """The page that says where the Voice comes from, and more about its licence."""
        folder = model.rpartition("/")[0]
        return self._url(f"{folder}/MODEL_CARD").replace("/resolve/", "/blob/")

    def _url(self, path: str) -> str:
        return f"{self._base}/{quote(path)}"


def _settings_of(model: Path) -> Path:
    return model.with_name(model.name + ".json")


def load_catalogue() -> dict[str, Any]:
    text = Path(__file__).with_name("voices.json").read_text(encoding="utf-8")
    catalogue: dict[str, Any] = json.loads(text)
    return catalogue
