import time
from collections.abc import Callable
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from rodnoy.app import App
from rodnoy.dub import DubEvent, Skipped, Spoken, Translated
from rodnoy.listener import Utterance
from rodnoy.settings import Settings
from rodnoy.terms import Term


class FakeEngine:
    """Stands in for the models, the GPU and SRT."""

    def __init__(self) -> None:
        self.started: list[tuple[str, str, Settings]] = []
        self.stopped: list[str] = []
        self.may_start = Event()
        self.may_start.set()
        self.fails_with: Exception | None = None

    def open(self, srt_port: int) -> None:
        pass

    def start(self, language: str, voice: str, settings: Settings) -> None:
        self.may_start.wait(5)
        if self.fails_with:
            raise self.fails_with
        self.started.append((language, voice, settings))

    def stop(self, language: str) -> None:
        self.stopped.append(language)

    def source_is_live(self) -> bool:
        return True

    def dub_is_live(self, language: str) -> bool:
        return True

    def close(self) -> None:
        pass


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture
def app(engine: FakeEngine, tmp_path: Path) -> App:
    return App(engine, tmp_path)


def dub(app: App, language: str = "ru") -> dict[str, Any]:
    return next(dub for dub in app.state()["dubs"] if dub["language"] == language)


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def start(app: App, language: str = "ru") -> None:
    app.start(language)
    wait_until(lambda: dub(app, language)["status"] == "running")


def utterance(number: int = 1, text: str = "Welcome.") -> Utterance:
    return Utterance(number, text, "en", ended_at=0, cut_seconds=0.4, recognise_seconds=0.3)


def report(app: App, *events: DubEvent) -> None:
    for event in events:
        app.on_dub("ru", event)


def test_a_dub_starts_with_its_voice_and_stops(app: App, engine: FakeEngine) -> None:
    start(app)
    assert [(language, voice) for language, voice, _ in engine.started] == [
        ("ru", "ru_RU-dmitri-medium")
    ]

    app.stop("ru")
    wait_until(lambda: dub(app)["status"] == "stopped")
    assert engine.stopped == ["ru"]


def test_a_dub_shows_that_it_is_starting(app: App, engine: FakeEngine) -> None:
    engine.may_start.clear()

    app.start("ru")

    assert dub(app)["status"] == "starting"
    engine.may_start.set()


def test_starting_twice_starts_once(app: App, engine: FakeEngine) -> None:
    engine.may_start.clear()
    app.start("ru")
    app.start("ru")
    engine.may_start.set()
    wait_until(lambda: dub(app)["status"] == "running")

    assert len(engine.started) == 1


def test_a_dub_that_cannot_start_says_why(app: App, engine: FakeEngine) -> None:
    engine.fails_with = RuntimeError("Cannot reach Ollama")

    app.start("ru")
    wait_until(lambda: dub(app)["status"] == "stopped")

    assert dub(app)["error"] == "Cannot reach Ollama"


def test_each_phrase_is_shown_with_its_translation_and_delay(app: App) -> None:
    app.on_utterance(utterance())
    report(app, Translated(utterance(), "Добро пожаловать.", 0.7, 0.2), Spoken(1, "x", 2.4))

    [phrase] = app.state()["phrases"]
    assert phrase["text"] == "Welcome."
    assert phrase["dubs"]["ru"] == {
        "text": "Добро пожаловать.",
        "status": "spoken",
        "delay": 2.4,
    }
    assert dub(app)["delay"] == 2.4


def test_a_skipped_phrase_says_why(app: App) -> None:
    app.on_utterance(utterance())
    report(app, Skipped(1, "Welcome.", "too late"))

    assert app.state()["phrases"][0]["dubs"]["ru"]["status"] == "too late"


def test_only_the_latest_phrases_are_kept(app: App) -> None:
    for number in range(1, 501):
        app.on_utterance(utterance(number))

    phrases = app.state()["phrases"]
    assert len(phrases) == 200
    assert phrases[-1]["number"] == 500


def test_settings_are_kept_between_runs(engine: FakeEngine, tmp_path: Path) -> None:
    App(engine, tmp_path).save_settings({"ollama_url": "http://10.0.0.5:11434", "srt_port": 9000})

    settings = App(engine, tmp_path).state()["settings"]
    assert settings["ollama_url"] == "http://10.0.0.5:11434"
    assert settings["srt_port"] == 9000
    assert settings["translate_others"] is False


def test_settings_cannot_change_while_a_dub_runs(app: App) -> None:
    start(app)

    with pytest.raises(ValueError, match="Stop every Dub"):
        app.save_settings({"srt_port": 9000})


@pytest.mark.parametrize(
    "wrong", [{"srt_port": 0}, {"srt_port": "x"}, {"ollama_url": "localhost"}, {"ollama_model": ""}]
)
def test_a_wrong_setting_is_refused(app: App, wrong: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        app.save_settings(wrong)


def test_a_dub_can_be_added_and_removed(app: App) -> None:
    app.add_dub("de")
    assert [dub["name"] for dub in app.state()["dubs"]] == ["Russian", "German"]

    app.remove_dub("ru")
    assert [dub["name"] for dub in app.state()["dubs"]] == ["German"]


def test_a_running_dub_cannot_be_removed(app: App) -> None:
    start(app)

    with pytest.raises(ValueError, match="Stop"):
        app.remove_dub("ru")


def test_a_dub_without_a_voice_does_not_start(app: App, engine: FakeEngine) -> None:
    app.add_dub("de")

    app.start("de")

    assert "Voice" in dub(app, "de")["error"]
    assert engine.started == []


def test_the_window_shows_the_srt_addresses(app: App) -> None:
    state = app.state()

    assert state["source"]["address"].endswith(":8890?streamid=publish:source")
    assert dub(app)["address"].endswith(":8890?streamid=read:ru")


SADHANA = {
    "source": " sadhana ",
    "variants": ["sadna", " "],
    "spellings": {"ru": "садхана", "de": ""},
    "pronunciations": {},
}


def test_an_edited_term_list_applies_at_once_and_is_kept(
    engine: FakeEngine, tmp_path: Path
) -> None:
    app = App(engine, tmp_path)
    app.save_terms([SADHANA])

    expected = Term(source="sadhana", variants=("sadna",), spellings={"ru": "садхана"})
    assert app.terms.terms == (expected,)
    assert App(engine, tmp_path).terms.terms == (expected,)


def test_the_same_term_twice_is_refused(app: App) -> None:
    with pytest.raises(ValueError, match="twice"):
        app.save_terms([SADHANA, {**SADHANA, "source": "Sadhana"}])


def test_a_misheard_word_becomes_a_variant(app: App) -> None:
    app.save_terms([SADHANA])

    app.add_variant("sadhana", " sudden ah, ")

    assert app.terms.correct("Your sudden ah.") == "Your sadhana."


def test_the_term_itself_is_no_variant(app: App) -> None:
    app.save_terms([SADHANA])

    app.add_variant("sadhana", "Sadhana")

    assert app.terms.terms[0].variants == ("sadna",)


def test_an_imported_list_adds_to_the_terms_and_replaces_the_same_ones(app: App) -> None:
    app.save_terms([SADHANA, {"source": "Aum"}])

    app.import_terms("term,ru\nSadhana,садхана новая\nMudra,мудра\n")

    assert [term["source"] for term in app.term_list()] == ["Sadhana", "Aum", "Mudra"]
    assert app.terms.terms[0].spellings == {"ru": "садхана новая"}
