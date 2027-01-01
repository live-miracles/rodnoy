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
from rodnoy.numbers import join_thousands, to_digits
from rodnoy.terms import Term, TermList

_CONTEXT_PHRASES = 3
_TIMEOUT = 15
# Loading the model from disk takes much longer than translating.
_LOAD_TIMEOUT = 180

# Tencent's translation models know their own prompts and no system message.
_HY_MT = "hy-mt"
# How to say “you” to an audience. Without it, a model mixes polite and familiar forms.
_POLITE_YOU = {"de": "Sie", "fr": "vous", "it": "voi", "ru": "вы"}
_FAMILIAR_YOU = {"de": "du", "fr": "tu", "it": "tu", "ru": "ты"}
# Without it, a model may answer in a dialect.
_FORMAL_ARABIC = "formal Modern Standard Arabic (الفصحى), no dialect"

_log = logging.getLogger(__name__)


class TranslationError(Exception):
    """Ollama gave no translation."""


class Translator:
    """Translates one Target language and remembers the last few phrases as context."""

    def __init__(
        self,
        url: str,
        model: str,
        source_language: str,
        target_language: str,
        subject: str = "",
        polite: bool = True,
    ) -> None:
        self._url = url.rstrip("/")
        self._model = model
        self._source = source_language
        self._target = target_language
        # Decides what a word means: without it, “breath” became “exhalation” in Russian.
        self._talk = f"a live talk on {subject}" if subject else "a live talk"
        self._you = (_POLITE_YOU if polite else _FAMILIAR_YOU).get(target_language)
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
        source = spoken_language or self._source
        if source == "en":
            digits = to_digits(text)
            # A term may hold a number, which must stay as it is listed.
            if terms.spoken_in(digits) == terms.spoken_in(text):
                text = digits
        messages = self._messages(text, terms, source)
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
        translation = join_thousands(translation, text)
        self._context.append((text, translation))
        return translation

    def _messages(self, text: str, terms: TermList, source: str) -> list[dict[str, str]]:
        known = [term for term in terms.spoken_in(text) if self._target in term.spellings]
        if _HY_MT in self._model.lower():
            return [{"role": "user", "content": self._hy_mt_prompt(text, known)}]
        target = language_name(self._target)
        system = (
            f"You are a simultaneous interpreter at {self._talk}. Translate what the speaker says "
            f"from {language_name(source)} into {target}. Use natural spoken {target}, as short as "
            "the meaning allows, because it is read aloud while the speaker goes on. A phrase may "
            "be an unfinished sentence: translate only what is there. "
            f"Reply with the {target} translation alone, without notes or quotation marks."
        )
        if self._you is not None:
            system += f" Always address the audience as “{self._you}”."
        if self._target == "ar":
            system += f" Write {_FORMAL_ARABIC}."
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

    def _hy_mt_prompt(self, text: str, known: Sequence[Term]) -> str:
        """The prompt of Hy-MT's model card, with its parts for terms, context and style."""
        prompt = ""
        if known:
            pairs = [
                f"{term.source} translates to {term.spellings[self._target]}" for term in known
            ]
            prompt += "\n".join(["Reference the following translations:", *pairs]) + "\n\n"
        if self._context:
            said = " ".join(source_text for source_text, _ in self._context)
            prompt += (
                f"[Background Information]\nThis is {self._talk}. The speaker just said: {said}\n\n"
            )
        style = f"accurate and natural, as said in {self._talk}"
        if self._you is not None:
            style += f", always addressing the audience as “{self._you}”"
        if self._target == "ar":
            style += f", {_FORMAL_ARABIC}"
        if any(letter.isdigit() for letter in text):
            # Written out, a number may come back as another one.
            style += ", numbers in digits (0-9)"
        return (
            f"{prompt}Please translate the following text into {language_name(self._target)}. "
            f"Note that the translation style must strictly conform to [{style}]. "
            "Only output the translated result without any additional explanation:\n\n"
            f"{text}"
        )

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
