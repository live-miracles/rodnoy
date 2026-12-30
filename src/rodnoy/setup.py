"""Gets the large parts rodnoy needs, once, and shows how far that is (ADR 0002)."""

import json
import logging
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from threading import Lock, Thread
from typing import Any

_CHECK_SECONDS = 3
# Ollama reports nothing while it checks a large download.
_PULL_TIMEOUT = 600

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Part:
    name: str
    size: int
    is_ready: Callable[[], bool]
    # Gets the part, reporting the number of bytes so far.
    install: Callable[[Callable[[int], None]], None]


class Setup:
    """Its methods may be called from any thread and do not wait for downloads."""

    def __init__(
        self,
        parts: Sequence[Part],
        ollama: Callable[[], tuple[str, str]],
        on_ready: Callable[[], None],
    ) -> None:
        self._parts = parts
        # The address of Ollama and the translation model, as set now.
        self._ollama_settings = ollama
        self._on_ready = on_ready
        self._lock = Lock()
        self._shown = {
            part.name: {
                "name": part.name,
                "size": part.size,
                "status": "ready" if part.is_ready() else "missing",
                "received": 0,
                "error": "",
            }
            for part in parts
        }
        self._ollama = {"status": "checking", "received": 0, "total": 0, "error": ""}

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ready": self._is_ready(),
                "parts": [dict(shown) for shown in self._shown.values()],
                "ollama": {**self._ollama, "model": self._ollama_settings()[1]},
            }

    def is_ready(self) -> bool:
        """Whether every part is here. Ollama does not count: it may be on another PC."""
        with self._lock:
            return self._is_ready()

    def _is_ready(self) -> bool:
        return all(shown["status"] == "ready" for shown in self._shown.values())

    def install(self) -> None:
        """Get every missing part, side by side."""
        for part in self._parts:
            shown = self._shown[part.name]
            with self._lock:
                if shown["status"] != "missing":
                    continue
                shown.update(status="installing", received=0, error="")
            Thread(target=self._install, args=(part, shown), daemon=True).start()

    def _install(self, part: Part, shown: dict[str, Any]) -> None:
        try:
            part.install(lambda received: shown.update(received=received))
        except Exception as error:
            # Whatever went wrong, the Operator must see it and be able to try again.
            _log.exception("Could not get %s", part.name)
            with self._lock:
                shown.update(status="missing", error=str(error) or type(error).__name__)
            return
        with self._lock:
            shown.update(status="ready")
            complete = self._is_ready()
        if complete:
            self._on_ready()

    def check_ollama(self) -> None:
        """Look whether Ollama answers and has the translation model."""
        url, model = self._ollama_settings()
        try:
            with urllib.request.urlopen(f"{url}/api/tags", timeout=_CHECK_SECONDS) as response:
                names = {entry["name"] for entry in json.load(response)["models"]}
        except Exception:
            # A wrong address fails in many ways, and none may leave the status at “checking”.
            status = "unreachable"
        else:
            # Ollama adds a tag to a model named without one.
            status = "ready" if {model, f"{model}:latest"} & names else "no model"
        with self._lock:
            if self._ollama["status"] != "pulling":
                self._ollama["status"] = status

    def pull_model(self) -> None:
        with self._lock:
            if self._ollama["status"] == "pulling":
                return
            self._ollama.update(status="pulling", received=0, total=0, error="")
        Thread(target=self._pull, daemon=True).start()

    def _pull(self) -> None:
        error = ""
        try:
            for received, total in _pull(*self._ollama_settings()):
                self._ollama.update(received=received, total=total)
        except Exception as failure:
            # Whatever went wrong, the Operator must see it and be able to try again.
            _log.exception("Could not get the translation model")
            error = str(failure) or type(failure).__name__
        with self._lock:
            self._ollama["status"] = "checking"
        self.check_ollama()
        with self._lock:
            self._ollama["error"] = error


def _pull(url: str, model: str) -> Iterator[tuple[int, int]]:
    """Let Ollama download the model, yielding the bytes received and in total."""
    request = urllib.request.Request(
        f"{url}/api/pull",
        data=json.dumps({"model": model}).encode(),
        headers={"Content-Type": "application/json"},
    )
    # One entry per file of the model, of which one holds nearly everything.
    files: dict[str, tuple[int, int]] = {}
    done = False
    with urllib.request.urlopen(request, timeout=_PULL_TIMEOUT) as response:
        for line in response:
            if not line.strip():
                continue
            report = json.loads(line)
            if "error" in report:
                raise ValueError(report["error"])
            done = report.get("status") == "success"
            if "digest" in report:
                files[report["digest"]] = (report.get("completed", 0), report.get("total", 0))
                yield (
                    sum(received for received, _ in files.values()),
                    sum(total for _, total in files.values()),
                )
    if not done:
        raise ValueError("The download broke off")
