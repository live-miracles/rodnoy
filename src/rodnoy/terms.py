"""The Term list: words and names that must not be translated, and how each is spelled."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial

# Scripts written without spaces between words: Thai, Lao, Khmer, Japanese kana and Chinese.
_UNSPACED = "\u0e00-\u0eff\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff"
# Vowel signs, as in Hindi, belong to a word, but regex's \w leaves them out.
_MARKS = "".join(
    chr(code) for code in range(0x300, 0x10000) if unicodedata.category(chr(code))[0] == "M"
)
_GAP = rf"(?:[^\w{_MARKS}]|_)+"
# Only in scripts with spaces does a letter next to a term make it part of a longer word.
_SPACED_MARKS = re.sub(f"[{_UNSPACED}]", "", _MARKS)
_LETTER = rf"(?:[^\W{_UNSPACED}]|[{_SPACED_MARKS}])"
_START = rf"(?<![^\W{_UNSPACED}])(?<![{_SPACED_MARKS}])"
_END = rf"(?!{_LETTER})"
# How long an ending may be, by the length of the word. A shorter word is matched whole: with an
# ending allowed, it would match unrelated words.
_LONGEST_ENDINGS = ((5, 3), (4, 2))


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
        self._spoken = [
            (term, _pattern([" ".join(_words(term.source))]))
            for term in self.terms
            if _words(term.source)
        ]

    def correct(self, text: str) -> str:
        """Replace each sounds-like variant with its term."""
        if self._variants is None:
            return text

        def term_for(match: re.Match[str]) -> str:
            found = str(match.group())
            # The pattern takes a few letters for the same that are not, such as i and ı.
            return self._corrections.get(" ".join(_words(found)), found)

        return self._variants.sub(term_for, text)

    def spoken_in(self, text: str) -> list[Term]:
        folded = _fold(text)
        return [term for term, pattern in self._spoken if pattern.search(folded)]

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
                text = _forms(spelling).sub(partial(_read_as, spelling, hint), text)
        return text


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _words(text: str) -> list[str]:
    """Lower-case words, without punctuation."""
    return [word for word in re.split(_GAP, _fold(text)) if word]


def _pattern(phrases: Sequence[str]) -> re.Pattern[str]:
    """Any of the phrases, word for word."""
    options = "|".join(_GAP.join(map(re.escape, phrase.split())) for phrase in phrases)
    return re.compile(rf"{_START}(?:{options}){_END}", re.IGNORECASE)


def _forms(words: Sequence[str]) -> re.Pattern[str]:
    """The words one after another, each perhaps with another grammatical ending."""
    forms = _GAP.join(f"({_forms_of(word)})" for word in words)
    return re.compile(rf"{_START}{forms}{_END}", re.IGNORECASE)


def _is_spelled(spelling: str, text: str) -> bool:
    return _forms(_words(spelling)).search(_fold(text)) is not None


def _forms_of(base: str) -> str:
    """A regex for the word and its grammatical forms."""
    longest = next((ending for length, ending in _LONGEST_ENDINGS if len(base) >= length), 0)
    if not longest or re.search(f"[{_UNSPACED}]", base):
        return re.escape(base)
    # An ending may replace the last letter (Махамудра, Махамудру) or follow it.
    return f"{re.escape(base[:-1])}{_LETTER}{{0,{longest}}}"


def _read_as(spelling: Sequence[str], hint: Sequence[str], match: re.Match[str]) -> str:
    """The hint for the spelling found, with the grammatical endings that one has."""
    found = [str(word) for word in match.groups()]
    if len(spelling) != len(hint):
        return " ".join(hint)
    return " ".join(
        read if word.casefold() == base.casefold() else read[:-1] + word[len(base) - 1 :]
        for base, read, word in zip(spelling, hint, found, strict=True)
    )
