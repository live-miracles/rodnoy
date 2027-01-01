import pytest

from rodnoy.sentences import Piece, SentenceJoiner


def say(joiner: SentenceJoiner, *texts: str, seconds: float = 3, language: str = "en") -> list[str]:
    """Add phrases that follow each other; return the texts that came out."""
    return [
        ready.text
        for index, text in enumerate(texts)
        for ready in joiner.add(Piece(text, language, index * seconds, (index + 1) * seconds))
    ]


def test_a_whole_sentence_does_not_wait() -> None:
    joiner = SentenceJoiner()

    assert say(joiner, "Close your eyes.") == ["Close your eyes."]
    assert joiner.held_since is None


def test_a_sentence_cut_by_a_pause_is_joined() -> None:
    texts = say(SentenceJoiner(), "You will see that", "one of your nostrils", "is dominant.")

    assert texts == ["You will see that one of your nostrils is dominant."]


def test_what_is_finished_does_not_wait_for_the_sentence_after_it() -> None:
    joiner = SentenceJoiner()

    assert say(joiner, "Look at it. Is it so? If you", "pay attention, you know.") == [
        "Look at it. Is it so?",
        "If you pay attention, you know.",
    ]


@pytest.mark.parametrize("text", ["And then...", "And then…", "I met Dr.", "It is 3.5", "So,"])
def test_this_is_not_the_end_of_a_sentence(text: str) -> None:
    assert say(SentenceJoiner(), text) == []


@pytest.mark.parametrize("text", ["He said “go.”", "Why?", "No!", "你好。"])
def test_this_is_the_end_of_a_sentence(text: str) -> None:
    assert say(SentenceJoiner(), text) == [text]


def test_a_sentence_that_does_not_end_is_passed_on_in_parts() -> None:
    texts = say(SentenceJoiner(), *["and so on"] * 10, seconds=5)

    assert texts == ["and so on and so on and so on"] * 3


def test_another_language_does_not_join() -> None:
    joiner = SentenceJoiner()
    say(joiner, "As they say")

    assert say(joiner, "So ist es.", language="de") == ["As they say", "So ist es."]


def test_an_unfinished_sentence_can_be_given_up() -> None:
    joiner = SentenceJoiner()
    say(joiner, "And so")
    assert joiner.held_since == 3

    assert [piece.text for piece in joiner.flush()] == ["And so"]
    assert joiner.flush() == []
