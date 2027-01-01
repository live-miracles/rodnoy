from collections.abc import Iterator
from typing import Any

import pytest
from fake_ollama import FakeOllama

from rodnoy.terms import Term, TermList
from rodnoy.translate import TranslationError, Translator

TERMS = TermList((Term(source="sadhana", spellings={"ru": "садхана"}),))


@pytest.fixture
def ollama() -> Iterator[FakeOllama]:
    fake = FakeOllama()
    yield fake
    fake.close()


def prompt_of(request: dict[str, Any]) -> str:
    return "\n".join(str(message["content"]) for message in request["messages"])


def test_a_phrase_comes_back_translated(ollama: FakeOllama) -> None:
    ollama.replies = [" Добро пожаловать. \n"]

    text = Translator(ollama.url, "qwen3:8b", "en", "ru").translate("Welcome.", TERMS)

    assert text == "Добро пожаловать."


def test_the_model_stays_loaded_and_does_not_think(ollama: FakeOllama) -> None:
    ollama.replies = ["Привет."]

    Translator(ollama.url, "qwen3:8b", "en", "ru").translate("Hello.", TERMS)

    [request] = ollama.requests
    assert request["model"] == "qwen3:8b"
    assert request["think"] is False
    assert request["keep_alive"] == -1
    assert request["stream"] is False


def test_only_the_terms_in_the_phrase_are_given_with_their_spelling(ollama: FakeOllama) -> None:
    ollama.replies = ["Ваша садхана.", "Привет."]
    translator = Translator(ollama.url, "m", "en", "ru")

    translator.translate("Your sadhana.", TERMS)
    Translator(ollama.url, "m", "en", "ru").translate("Hello.", TERMS)

    assert "садхана" in prompt_of(ollama.requests[0])
    assert "садхана" not in prompt_of(ollama.requests[1])


def test_the_last_few_phrases_are_given_as_context(ollama: FakeOllama) -> None:
    ollama.replies = ["Р1", "Р2", "Р3", "Р4", "Р5"]
    translator = Translator(ollama.url, "m", "en", "ru")

    for number in range(1, 6):
        translator.translate(f"Phrase {number}", TermList())

    last = prompt_of(ollama.requests[-1])
    assert "Phrase 4" in last
    assert "Р4" in last
    assert "Phrase 1" not in last


def test_a_wrongly_spelled_term_is_asked_for_once_more(ollama: FakeOllama) -> None:
    ollama.replies = ["Ваша практика важна.", "Ваша садхана важна."]

    text = Translator(ollama.url, "m", "en", "ru").translate("Your sadhana matters.", TERMS)

    assert text == "Ваша садхана важна."
    assert len(ollama.requests) == 2


def test_a_term_wrong_twice_does_not_hold_up_the_dub(ollama: FakeOllama) -> None:
    ollama.replies = ["Ваша практика.", "Ваш путь."]

    text = Translator(ollama.url, "m", "en", "ru").translate("Your sadhana.", TERMS)

    assert text == "Ваш путь."
    assert len(ollama.requests) == 2


def test_numbers_are_sent_as_digits(ollama: FakeOllama) -> None:
    ollama.replies = ["Более 72 000 нади."]

    text = Translator(ollama.url, "m", "en", "ru").translate("Seventy two thousand nadis.", TERMS)

    assert ollama.requests[0]["messages"][-1]["content"] == "72000 nadis."
    assert text == "Более 72000 нади."


def test_a_number_in_a_term_stays_as_listed(ollama: FakeOllama) -> None:
    ollama.replies = ["Сто двенадцать путей."]
    terms = TermList((Term("Forty Eight Ways", spellings={"ru": "Сто двенадцать путей"}),))

    Translator(ollama.url, "m", "en", "ru").translate("Forty eight ways.", terms)

    assert ollama.requests[0]["messages"][-1]["content"] == "Forty eight ways."


def test_numbers_in_another_language_than_english_stay(ollama: FakeOllama) -> None:
    ollama.replies = ["Привет."]

    Translator(ollama.url, "m", "de", "ru").translate("Ten Brink", TERMS)

    assert ollama.requests[0]["messages"][-1]["content"] == "Ten Brink"


def test_hy_mt_gets_its_own_prompt_in_one_message(ollama: FakeOllama) -> None:
    ollama.replies = ["Добро пожаловать.", "Ваша садхана."]
    translator = Translator(ollama.url, "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", "en", "ru")

    translator.translate("Welcome.", TERMS)
    translator.translate("Your sadhana.", TERMS)

    [message] = ollama.requests[-1]["messages"]
    assert message["role"] == "user"
    assert message["content"].startswith("Reference the following translations:\n")
    assert "sadhana translates to садхана" in message["content"]
    assert "Welcome." in message["content"]
    assert "into Russian" in message["content"]
    assert message["content"].endswith(":\n\nYour sadhana.")


@pytest.mark.parametrize("model", ["hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", "qwen3:8b"])
def test_arabic_is_asked_for_without_dialect(ollama: FakeOllama, model: str) -> None:
    ollama.replies = ["أهلا.", "Привет."]

    Translator(ollama.url, model, "en", "ar").translate("Hello.", TERMS)
    Translator(ollama.url, model, "en", "ru").translate("Hello.", TERMS)

    assert "Modern Standard Arabic" in prompt_of(ollama.requests[0])
    assert "Arabic" not in prompt_of(ollama.requests[1])


@pytest.mark.parametrize("model", ["hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", "qwen3:8b"])
def test_the_audience_is_addressed_politely_or_familiarly(ollama: FakeOllama, model: str) -> None:
    ollama.replies = ["Привет.", "Привет."]

    Translator(ollama.url, model, "en", "ru").translate("Hello.", TERMS)
    Translator(ollama.url, model, "en", "ru", polite=False).translate("Hello.", TERMS)

    assert "“вы”" in prompt_of(ollama.requests[0])
    assert "“ты”" in prompt_of(ollama.requests[1])


@pytest.mark.parametrize("model", ["hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M", "qwen3:8b"])
def test_the_subject_of_the_talk_is_given(ollama: FakeOllama, model: str) -> None:
    ollama.replies = ["Привет.", "Привет."]

    Translator(ollama.url, model, "en", "ru", "sea birds").translate("Hello.", TERMS)
    Translator(ollama.url, model, "en", "ru").translate("Hello.", TERMS)

    assert "a live talk on sea birds" in prompt_of(ollama.requests[0])
    assert "a live talk on" not in prompt_of(ollama.requests[1])


def test_an_ollama_error_is_reported(ollama: FakeOllama) -> None:
    ollama.status = 500

    with pytest.raises(TranslationError):
        Translator(ollama.url, "m", "en", "ru").translate("Hello.", TERMS)


def test_an_unreachable_ollama_is_reported() -> None:
    with pytest.raises(TranslationError):
        Translator("http://127.0.0.1:9", "m", "en", "ru").translate("Hello.", TERMS)


def test_an_empty_translation_is_an_error(ollama: FakeOllama) -> None:
    ollama.replies = [""]

    with pytest.raises(TranslationError):
        Translator(ollama.url, "m", "en", "ru").translate("Hello.", TERMS)


def test_a_reply_that_breaks_off_is_an_error(ollama: FakeOllama) -> None:
    ollama.replies = ["Привет."]
    ollama.breaks_after = 0

    with pytest.raises(TranslationError):
        Translator(ollama.url, "m", "en", "ru").translate("Hello.", TERMS)


def test_a_second_try_that_fails_keeps_the_first_translation(ollama: FakeOllama) -> None:
    ollama.replies = ["Ваша практика.", "Ваша садхана."]
    ollama.breaks_after = 1

    text = Translator(ollama.url, "m", "en", "ru").translate("Your sadhana.", TERMS)

    assert text == "Ваша практика."


def test_an_answer_without_a_translation_is_an_error(ollama: FakeOllama) -> None:
    ollama.body = b"{}"

    with pytest.raises(TranslationError):
        Translator(ollama.url, "m", "en", "ru").translate("Hello.", TERMS)
