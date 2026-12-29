import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any, override

import pytest

from rodnoy.terms import Term, TermList
from rodnoy.translate import TranslationError, Translator

TERMS = TermList((Term(source="sadhana", spellings={"ru": "садхана"}),))


class FakeOllama:
    """Answers /api/chat with the next of its replies and keeps what it was asked."""

    def __init__(self) -> None:
        self.replies: list[str] = []
        self.status = 200
        self.breaks_after: int | None = None
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers["Content-Length"])
                fake.requests.append(json.loads(self.rfile.read(size)))
                content = fake.replies.pop(0) if fake.replies else ""
                body = json.dumps({"message": {"role": "assistant", "content": content}}).encode()
                failed = fake.breaks_after is not None and len(fake.requests) > fake.breaks_after
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[: len(body) // 2] if failed else body)

            @override
            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()


@pytest.fixture
def ollama() -> Iterator[FakeOllama]:
    fake = FakeOllama()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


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
