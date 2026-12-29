"""The Term list: words and names that must not be translated, and how each is spelled."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial

# Scripts written without spaces between words: Thai, Lao, Khmer, Japanese kana and Chinese.
_NO_SPACES = re.compile(r"[\u0e00-\u0eff\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff]")
# Vowel signs, as in Hindi, belong to a word, but regex's \w leaves them out.
_MARKS = "".join(
    chr(code) for code in range(0x300, 0x10000) if unicodedata.category(chr(code))[0] == "M"
)
_LETTER = rf"[\w{_MARKS}]"
_GAP = rf"(?:[^\w{_MARKS}]|_)+"
# Words this short are matched whole: with an ending allowed, they would match unrelated words.
_SHORTEST_WITH_ENDING = 5
_LONGEST_ENDING = 3


@dataclass(frozen=True)
class Term:
    source: str
    # What speech recognition tends to write instead of the term.
    variants: tuple[str, ...] = ()
    # The base spelling per Target language code.
    spellings: Mapping[str, str] = field(default_factory=dict)
    # How the Voice should read the spelling, per Target language code. Never shown.
    pronunciations: Mapping[str, str] = field(default_factory=dict)


def is_new_variant(term: Term, text: str) -> bool:
    words = _words(text)
    return bool(words) and words not in [_words(known) for known in (term.source, *term.variants)]


class TermList:
    def __init__(self, terms: Sequence[Term] = ()) -> None:
        self.terms = tuple(terms)
        self._corrections = {
            " ".join(_words(variant)): term.source
            for term in self.terms
            for variant in term.variants
            if _words(variant)
        }
        # Longest first, so a variant is not hidden by a shorter one it starts with.
        variants = sorted(self._corrections, key=len, reverse=True)
        self._variants = _pattern(variants) if variants else None

    def correct(self, text: str) -> str:
        """Replace each sounds-like variant with its term."""
        if self._variants is None:
            return text
        return self._variants.sub(
            lambda match: self._corrections[" ".join(_words(match.group()))], text
        )

    def spoken_in(self, text: str) -> list[Term]:
        words = _words(text)
        return [term for term in self.terms if _position(_words(term.source), words) is not None]

    def missing(self, source_text: str, translation: str, language: str) -> list[Term]:
        """The terms spoken in the Source whose listed spelling the translation lacks."""
        return [
            term
            for term in self.spoken_in(source_text)
            if language in term.spellings and not _is_spelled(term.spellings[language], translation)
        ]

    def pronounce(self, text: str, language: str) -> str:
        """The text as the Voice should read it, with each pronunciation hint in place."""
        for term in self.terms:
            spelling = term.spellings.get(language, "").split()
            hint = term.pronunciations.get(language, "").split()
            if spelling and hint:
                forms = _GAP.join(f"({_forms_of(word)})" for word in spelling)
                text = re.sub(
                    rf"(?<!{_LETTER}){forms}(?!{_LETTER})",
                    partial(_read_as, spelling, hint),
                    text,
                    flags=re.IGNORECASE,
                )
        return text


def _words(text: str) -> list[str]:
    """Lower-case words, without punctuation."""
    text = unicodedata.normalize("NFC", text).casefold()
    return [word for word in re.split(_GAP, text) if word]


def _pattern(phrases: Sequence[str]) -> re.Pattern[str]:
    options = "|".join(_GAP.join(map(re.escape, phrase.split())) for phrase in phrases)
    return re.compile(rf"(?<!{_LETTER})(?:{options})(?!{_LETTER})", re.IGNORECASE)


def _position(wanted: Sequence[str], words: Sequence[str]) -> int | None:
    for start in range(len(words) - len(wanted) + 1):
        if wanted and list(words[start : start + len(wanted)]) == list(wanted):
            return start
    return None


def _is_spelled(spelling: str, text: str) -> bool:
    if _NO_SPACES.search(spelling):
        return spelling in text
    wanted, words = _words(spelling), _words(text)
    return any(
        all(_is_form_of(*pair) for pair in zip(wanted, words[start:], strict=False))
        for start in range(len(words) - len(wanted) + 1)
    )


def _is_form_of(base: str, word: str) -> bool:
    """Whether the word is the base spelling, perhaps with another grammatical ending."""
    return re.fullmatch(_forms_of(base), word) is not None


def _forms_of(base: str) -> str:
    """A regex for the word and its grammatical forms."""
    if len(base) < _SHORTEST_WITH_ENDING:
        return re.escape(base)
    # An ending may replace the last letter (Махамудра, Махамудру) or follow it.
    return f"{re.escape(base[:-1])}{_LETTER}{{0,{_LONGEST_ENDING}}}"


def _read_as(spelling: Sequence[str], hint: Sequence[str], match: re.Match[str]) -> str:
    """The hint for the spelling found, with the grammatical endings that one has."""
    found = [str(word) for word in match.groups()]
    if len(spelling) != len(hint):
        return " ".join(hint)
    return " ".join(
        read if word.casefold() == base.casefold() else read[:-1] + word[len(base) - 1 :]
        for base, read, word in zip(spelling, hint, found, strict=True)
    )
