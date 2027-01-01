import pytest

from rodnoy.numbers import join_thousands, to_digits


@pytest.mark.parametrize(
    ("text", "digits"),
    [
        ("Every forty to forty eight minutes.", "Every 40 to 48 minutes."),
        ("A Forty-Eight-day mandala", "A 48-day mandala"),
        ("seventy two thousand nadis", "72000 nadis"),
        ("one hundred and twelve ways", "112 ways"),
        ("two thousand and ten", "2010"),
        ("nineteen hundred", "1900"),
        ("one thousand two hundred thirty four", "1234"),
        ("twenty and thirty", "twenty and thirty"),
    ],
)
def test_a_number_becomes_digits(text: str, digits: str) -> None:
    assert to_digits(text) == digits


@pytest.mark.parametrize(
    "text",
    [
        "one of your nostrils",
        "one or two of them",
        "at six thirty in the morning",
        "in twenty twenty four",
        "one two three four",
        "the twenty first century",
        "twenty point five",
        "two hundred million years",
        "twenty five million years",
        "one hundred twenty point five",
        "thousands of hundreds",
        "someone, often, in his twenties",
        "We have 48 minutes.",
    ],
)
def test_what_is_no_clear_number_stays(text: str) -> None:
    assert to_digits(text) == text


@pytest.mark.parametrize("separator", [" ", "\u00a0", "\u202f"])
def test_a_number_is_written_as_the_voice_can_read_it(separator: str) -> None:
    translation = join_thousands(f"Более 72{separator}000 нади.", "More than 72000 nadis.")

    assert translation == "Более 72000 нади."


def test_arabic_digits_are_joined_too() -> None:
    assert join_thousands("٧٢٬٠٠٠", "72000") == "٧٢٠٠٠"


def test_two_numbers_next_to_each_other_stay_apart() -> None:
    assert join_thousands("В 20 100 человек", "In 20, 100 people") == "В 20 100 человек"
