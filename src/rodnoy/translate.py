"""Translates phrases with a local LLM served by Ollama."""

import http.client
import json
import logging
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Sequence
from typing import Any

from rodnoy.languages import language_name
from rodnoy.terms import Term, TermList

_CONTEXT_PHRASES = 3
_TIMEOUT = 15
# Loading the model from disk takes much longer than translating.
_LOAD_TIMEOUT = 180

_log = logging.getLogger(__name__)


class TranslationError(Exception):
    """Ollama gave no translation."""


class Translator:
    """Translates one Target language and remembers the last few phrases as context."""

    def __init__(self, url: str, model: str, source_language: str, target_language: str) -> None:
        self._url = url.rstrip("/")
        self._model = model
        self._source = source_language
        self._target = target_language
        self._context: deque[tuple[str, str]] = deque(maxlen=_CONTEXT_PHRASES)

    def load(self) -> None:
        """Load the model into GPU memory, so the first phrase does not wait for it."""
        # With a real phrase: right after loading, the first one can stall for a long time.
        self._chat(self._messages("Hello.", TermList(), self._source), _LOAD_TIMEOUT)

    def release(self) -> None:
        """Let Ollama unload the model after a while, unless something else uses it."""
        self._chat([], _TIMEOUT, keep_alive="5m")

    def translate(self, text: str, terms: TermList, spoken_language: str | None = None) -> str:
        """Translate one phrase, from the Source language unless told another was spoken."""
        messages = self._messages(text, terms, spoken_language or self._source)
        translation = self._ask(messages)
        missing = terms.missing(text, translation, self._target)
        if missing:
            # Once only: a late Dub is worse than a misspelled term.
            again = {
                "role": "user",
                "content": "Translate it again, using these terms exactly as listed, "
                f"grammatical endings aside:\n{self._spellings(missing)}",
            }
            try:
                translation = self._ask(
                    [*messages, {"role": "assistant", "content": translation}, again]
                )
            except TranslationError as error:
                _log.warning("Kept a translation with a misspelled term: %s", error)
        self._context.append((text, translation))
        return translation

    def _messages(self, text: str, terms: TermList, source: str) -> list[dict[str, str]]:
        target = language_name(self._target)
        system = (
            f"You are a simultaneous interpreter at a live talk. Translate what the speaker says "
            f"from {language_name(source)} into {target}. Use natural spoken {target}, as short as "
            "the meaning allows, because it is read aloud while the speaker goes on. A phrase may "
            "be an unfinished sentence: translate only what is there. "
            f"Reply with the {target} translation alone, without notes or quotation marks."
        )
        known = [term for term in terms.spoken_in(text) if self._target in term.spellings]
        if known:
            system += (
                "\nWrite these terms as listed, changing only the grammatical ending where "
                f"{target} needs it:\n{self._spellings(known)}"
            )
        messages = [{"role": "system", "content": system}]
        for source_text, translation in self._context:
            messages += [
                {"role": "user", "content": source_text},
                {"role": "assistant", "content": translation},
            ]
        return [*messages, {"role": "user", "content": text}]

    def _spellings(self, terms: Sequence[Term]) -> str:
        return "\n".join(f"{term.source} = {term.spellings[self._target]}" for term in terms)

    def _ask(self, messages: list[dict[str, str]]) -> str:
        reply = self._chat(messages, _TIMEOUT)
        try:
            content = reply["message"]["content"]
        except (KeyError, TypeError) as error:
            raise TranslationError("Ollama's answer holds no translation") from error
        text = " ".join(str(content).split())
        if not text:
            raise TranslationError("Ollama returned an empty translation")
        return text

    def _chat(
        self, messages: list[dict[str, str]], timeout: float, keep_alive: str | int = -1
    ) -> dict[str, Any]:
        body = {
            "model": self._model,
            "messages": messages,
            "think": False,
            "stream": False,
            # -1 keeps the model loaded for the whole show.
            "keep_alive": keep_alive,
            "options": {"temperature": 0.2, "num_ctx": 2048, "num_predict": 300},
        }
        request = urllib.request.Request(
            f"{self._url}/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                reply: dict[str, Any] = json.load(response)
                return reply
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace").strip()
            raise TranslationError(f"Ollama answered {error.code}: {detail}") from error
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise TranslationError(f"Cannot reach Ollama at {self._url}: {error}") from error
