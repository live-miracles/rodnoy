"""Numbers written as digits, which translation models get wrong less often than words."""

import re

_SMALL: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_WORD = "|".join((*_SMALL, *_TENS, "hundred", "thousand"))
# What makes the words before it something else than a whole number.
_NOT_AFTER = (
    "first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|hundredth|thousandth|"
    "million|billion|trillion|point"
)
_NUMBER = re.compile(
    # Atomic, or “twenty five million” would be found as “twenty”.
    rf"(?<![\w-])(?>(?:{_WORD})\b(?:[ -]+(?:and +)?(?:{_WORD})\b)*)(?![ -]+(?:{_NOT_AFTER})\b)",
    re.IGNORECASE,
)
# Below this, a word is often no count: “one of you”, “the two of them”.
_LOWEST = 10
# 72 000, with any of the spaces or the Arabic separator that Voices read digit by digit.
_GROUPED = re.compile(r"(?<!\d)\d{1,3}(?:[ \u00a0\u202f\u2009\u066c]\d{3})+(?!\d)")


def to_digits(text: str) -> str:
    """Write the English numbers from ten on as digits, and leave whatever is unclear.

    Times and years, such as “six thirty” and “twenty twenty four”, stay as they are.
    """

    def digits(match: re.Match[str]) -> str:
        words = re.split(r"[ -]+", match.group().lower())
        value = _value(words)
        return match.group() if value is None or value < _LOWEST else str(value)

    return _NUMBER.sub(digits, text)


def join_thousands(translation: str, text: str) -> str:
    """Write the text's numbers in the translation without separators, as Voices need them."""

    def joined(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group())
        return digits if re.search(rf"(?<!\d){int(digits)}(?!\d)", text) else match.group()

    return _GROUPED.sub(joined, translation)


def _value(words: list[str]) -> int | None:
    """The number the words make, or None if they are not one number."""
    if words.count("thousand") > 1:
        return None
    if "thousand" not in words:
        return _below_thousand(words)
    at = words.index("thousand")
    thousands = _below_thousand(words[:at])
    rest = words[at + 1 :]
    if rest[:1] == ["and"]:
        rest = rest[1:]
    below = _below_thousand(rest) if rest else 0
    return None if thousands is None or below is None else thousands * 1000 + below


def _below_thousand(words: list[str]) -> int | None:
    if words[1:2] == ["hundred"] and words[0] in _SMALL:
        rest = words[2:]
        if rest[:1] == ["and"]:
            rest = rest[1:]
        below = _below_hundred(rest) if rest else 0
        return None if below is None else _SMALL[words[0]] * 100 + below
    return _below_hundred(words)


def _below_hundred(words: list[str]) -> int | None:
    match words:
        case [word] if word in _SMALL:
            return _SMALL[word]
        case [word] if word in _TENS:
            return _TENS[word]
        case [tens, unit] if tens in _TENS and _SMALL.get(unit, 10) < 10:
            return _TENS[tens] + _SMALL[unit]
        case _:
            return None
