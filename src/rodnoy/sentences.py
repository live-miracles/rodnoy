"""Joins phrases into whole sentences, because half a sentence does not translate well."""

import re
from dataclasses import dataclass

# A sentence that goes on for longer is passed on unfinished, so the Dub does not fall far behind.
_LONGEST_SECONDS = 15

# A full stop, unless it is one of three or ends a title; then quotes, and a space or the end.
_END = re.compile(
    r"(?:(?<![.…])(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bSt)\.(?!\.)|[!?]|[。！？])"
    r"[\"'”’»)]*(?:\s+|$)|(?<=[。！？])"
)


@dataclass(frozen=True)
class Piece:
    """The text of one phrase. Times are on this PC's monotonic clock."""

    text: str
    language: str
    started_at: float
    ended_at: float


class SentenceJoiner:
    """Holds an unfinished sentence until the rest of it was said."""

    def __init__(self) -> None:
        self._held: Piece | None = None

    @property
    def held_since(self) -> float | None:
        """When the speaker stopped in the middle of the sentence that is held."""
        return self._held.ended_at if self._held else None

    def add(self, piece: Piece) -> list[Piece]:
        """Take the next phrase; return what can be translated now."""
        ready = []
        if self._held and self._held.language != piece.language:
            ready += self.flush()
        text, started_at = piece.text, piece.started_at
        if self._held:
            text, started_at = f"{self._held.text} {text}", self._held.started_at
            self._held = None
        ends = [match.end() for match in _END.finditer(text)]
        cut = ends[-1] if ends else 0
        if piece.ended_at - started_at >= _LONGEST_SECONDS and not cut:
            cut = len(text)
        finished, rest = text[:cut].strip(), text[cut:].strip()
        if finished:
            ready.append(Piece(finished, piece.language, started_at, piece.ended_at))
        if rest:
            # What is left began in this phrase if anything before it was finished.
            began = piece.started_at if finished else started_at
            self._held = Piece(rest, piece.language, began, piece.ended_at)
        return ready

    def flush(self) -> list[Piece]:
        """Give up waiting for the rest of the sentence."""
        held, self._held = self._held, None
        return [held] if held else []
