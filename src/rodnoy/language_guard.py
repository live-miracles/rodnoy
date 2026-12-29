"""Decides which speech is translated, by the language it is in."""

from dataclasses import dataclass

# Below this, Whisper is guessing: music and chanting end up here.
_CONFIDENT = 0.5
# How long another language must be spoken before rodnoy follows it.
_SWITCH_SECONDS = 7


@dataclass(frozen=True)
class Heard:
    """The language Whisper heard in one phrase."""

    language: str
    confidence: float
    seconds: float


class LanguageGuard:
    def __init__(self, source_language: str, translate_others: bool = False) -> None:
        self._source_language = source_language
        self._translate_others = translate_others
        self._other = ""
        self._other_seconds = 0.0

    def allows(self, heard: Heard) -> bool:
        """Whether to translate this phrase. Call it once for each phrase, in order."""
        if heard.confidence < _CONFIDENT:
            return False
        if heard.language == self._source_language:
            self._other = ""
            return True
        if heard.language != self._other:
            self._other = heard.language
            self._other_seconds = 0.0
        self._other_seconds += heard.seconds
        return self._translate_others and self._other_seconds >= _SWITCH_SECONDS
