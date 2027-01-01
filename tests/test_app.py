import json
import time
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from rodnoy.app import App
from rodnoy.download import DownloadError
from rodnoy.dub import DubEvent, Skipped, Spoken, Translated
from rodnoy.listener import Utterance
from rodnoy.settings import Settings
from rodnoy.terms import Term
from rodnoy.voices import VoiceStore


class FakeEngine:
    """Stands in for the models, the GPU and SRT."""

    def __init__(self) -> None:
        self.started: list[tuple[str, str, Settings]] = []
        self.stopped: list[str] = []
        self.may_start = Event()
        self.may_start.set()
        self.fails_with: Exception | None = None
        self.opened: list[int] = []
        self.open_fails_with: Exception | None = None
        self.played: list[Path] = []
        self.playing = False

    def open(self, srt_port: int) -> None:
        if self.open_fails_with:
            raise self.open_fails_with
        self.opened.append(srt_port)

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

    def play_file(self, file: Path) -> None:
        self.played.append(file)
        self.playing = True

    def stop_file(self) -> None:
        self.playing = False

    def file_is_playing(self) -> bool:
        return self.playing

    def file_error(self) -> str:
        return ""

    def listen_url(self, path: str) -> str:
        return f"http://listen/{path}"

    def preview_url(self) -> str:
        return "http://preview"

    def close(self) -> None:
        pass


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine()


PINNED = b"a Voice"

CATALOGUE = {
    "base": "https://voices.example",
    "voices": [
        {
            "key": key,
            "language": key[:2],
            "region": "",
            "name": key[6:],
            "quality": "medium",
            "gender": "male",
            "licence": "CC0",
            "non_commercial": False,
            "model": f"{key}.onnx",
            "size": 1000,
            "model_sha256": sha256(PINNED).hexdigest(),
            "settings_sha256": sha256(PINNED).hexdigest(),
            "sample": f"{key}.mp3",
        }
        for key in ("ru_RU-dmitri-medium", "ru_RU-denis-medium", "de_DE-karlsson-low")
    ],
}


class FakeSite:
    """Stands in for the site the Voices come from."""

    def __init__(self) -> None:
        self.fails = False
        self.set_up = True
        self.may_finish = Event()
        self.may_finish.set()

    def download(
        self, url: str, sha256: str, target: Path, on_progress: Callable[[int], None]
    ) -> None:
        on_progress(400)
        if url.endswith(".onnx"):
            self.may_finish.wait(5)
        if self.fails:
            raise DownloadError("the download broke off")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(PINNED)


@pytest.fixture
def site() -> FakeSite:
    return FakeSite()


@pytest.fixture
def app(engine: FakeEngine, site: FakeSite, tmp_path: Path) -> App:
    return open_app(engine, site, tmp_path)


def open_app(engine: FakeEngine, site: FakeSite, folder: Path, voice: bytes = PINNED) -> App:
    (folder / "voices").mkdir(exist_ok=True)
    (folder / "voices" / "ru_RU-dmitri-medium.onnx").write_bytes(voice)
    (folder / "voices" / "ru_RU-dmitri-medium.onnx.json").write_bytes(PINNED)
    return App(
        engine, folder, VoiceStore(folder / "voices", CATALOGUE, site.download), lambda: site.set_up
    )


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
    report(app, Skipped(1, "Welcome.", "Piper did not speak"))

    assert app.state()["phrases"][0]["dubs"]["ru"]["status"] == "Piper did not speak"


def test_only_the_latest_phrases_are_kept(app: App) -> None:
    for number in range(1, 501):
        app.on_utterance(utterance(number))

    phrases = app.state()["phrases"]
    assert len(phrases) == 200
    assert phrases[-1]["number"] == 500


def test_settings_are_kept_between_runs(engine: FakeEngine, site: FakeSite, tmp_path: Path) -> None:
    open_app(engine, site, tmp_path).save_settings(
        {"ollama_url": "http://10.0.0.5:11434", "srt_port": 9000}
    )

    settings = open_app(engine, site, tmp_path).state()["settings"]
    assert settings["ollama_url"] == "http://10.0.0.5:11434"
    assert settings["srt_port"] == 9000
    assert settings["translate_others"] is False


def test_the_theme_can_change_while_a_dub_runs_and_is_kept(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    app = open_app(engine, site, tmp_path)
    assert app.state()["settings"]["theme"] == "dark"
    start(app)
    app.choose_theme("light")

    assert open_app(engine, site, tmp_path).state()["settings"]["theme"] == "light"


def test_an_unknown_theme_is_refused(app: App) -> None:
    with pytest.raises(ValueError):
        app.choose_theme("pink")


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


def test_the_subject_of_the_talk_is_kept_and_can_be_cleared(app: App) -> None:
    app.save_settings({"subject": " yoga  and meditation "})
    assert app.state()["settings"]["subject"] == "yoga and meditation"

    app.save_settings({"subject": ""})
    assert app.state()["settings"]["subject"] == ""


def test_the_polite_form_can_be_turned_off(app: App) -> None:
    assert app.state()["settings"]["polite"] is True

    app.save_settings({"polite": False})

    assert app.state()["settings"]["polite"] is False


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
    assert (state["source"]["port"], state["source"]["stream_id"]) == (8890, "publish:source")
    assert dub(app)["address"].endswith(":8890?streamid=read:ru")


def test_the_source_and_each_dub_can_be_listened_to(app: App) -> None:
    assert app.state()["source"]["listen"] == "http://listen/source"
    assert dub(app)["listen"] == "http://listen/ru"


def test_headphones_and_volumes_can_change_while_a_dub_runs_and_are_kept(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    app = open_app(engine, site, tmp_path)
    assert app.state()["settings"]["headphones"] == ""
    start(app)

    app.choose_headphones("Headphones (USB)")
    app.set_volume("source", 20)
    app.set_volume("dub", 80)
    app.set_ducking({"ducking": False, "duck_reduced_db": -30})

    settings = open_app(engine, site, tmp_path).state()["settings"]
    assert settings["headphones"] == "Headphones (USB)"
    assert (settings["source_volume"], settings["dub_volume"]) == (20, 80)
    assert (settings["ducking"], settings["duck_reduced_db"]) == (False, -30)


@pytest.mark.parametrize(("of", "percent"), [("source", 101), ("source", -1), ("vMix", 50)])
def test_a_wrong_volume_is_refused(app: App, of: str, percent: int) -> None:
    with pytest.raises(ValueError):
        app.set_volume(of, percent)


def test_a_chosen_file_is_played_and_stopped(app: App, engine: FakeEngine, tmp_path: Path) -> None:
    talk = tmp_path / "talk.mp4"
    talk.touch()

    app.choose_file(talk)
    assert app.state()["file"] == {"name": "talk.mp4", "playing": False, "error": ""}

    app.play_file()
    assert engine.played == [talk]
    assert app.state()["file"]["playing"]

    app.stop_file()
    assert not app.state()["file"]["playing"]


def test_choosing_another_file_stops_the_one_that_plays(
    app: App, engine: FakeEngine, tmp_path: Path
) -> None:
    (tmp_path / "talk.mp4").touch()
    app.choose_file(tmp_path / "talk.mp4")
    app.play_file()

    app.choose_file(tmp_path / "other.wav")

    assert not engine.playing


def test_no_file_is_played_before_one_is_chosen(app: App) -> None:
    with pytest.raises(ValueError, match="Choose a file"):
        app.play_file()


def test_a_file_that_has_gone_is_not_played(app: App, engine: FakeEngine, tmp_path: Path) -> None:
    app.choose_file(tmp_path / "gone.wav")

    with pytest.raises(ValueError, match=r"gone\.wav"):
        app.play_file()
    assert engine.played == []


SADHANA = {
    "source": " sadhana ",
    "variants": ["sadna", " "],
    "spellings": {"ru": "садхана", "de": ""},
    "pronunciations": {},
}


def test_an_edited_term_list_applies_at_once_and_is_kept(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    app = open_app(engine, site, tmp_path)
    app.save_terms([SADHANA])

    expected = Term(source="sadhana", variants=("sadna",), spellings={"ru": "садхана"})
    assert app.terms.terms == (expected,)
    assert open_app(engine, site, tmp_path).terms.terms == (expected,)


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


def voice(app: App, key: str) -> dict[str, Any]:
    return next(voice for voice in app.voices() if voice["key"] == key)


def test_a_voice_is_downloaded_with_its_progress(app: App, site: FakeSite) -> None:
    site.may_finish.clear()
    app.download_voice("ru_RU-denis-medium")
    wait_until(lambda: app.state()["downloads"]["ru_RU-denis-medium"]["received"] == 400)
    assert not voice(app, "ru_RU-denis-medium")["installed"]

    site.may_finish.set()
    wait_until(lambda: app.state()["downloads"] == {})

    assert voice(app, "ru_RU-denis-medium")["installed"]


def test_a_failed_download_says_why_and_can_be_tried_again(app: App, site: FakeSite) -> None:
    site.fails = True
    app.download_voice("ru_RU-denis-medium")
    wait_until(lambda: bool(app.state()["downloads"]["ru_RU-denis-medium"]["error"]))

    site.fails = False
    app.download_voice("ru_RU-denis-medium")

    wait_until(lambda: voice(app, "ru_RU-denis-medium")["installed"])


def test_the_chosen_voice_speaks_from_the_next_start(app: App, engine: FakeEngine) -> None:
    app.download_voice("ru_RU-denis-medium")
    wait_until(lambda: voice(app, "ru_RU-denis-medium")["installed"])

    app.choose_voice("ru", "ru_RU-denis-medium")
    start(app)

    assert engine.started[0][1] == "ru_RU-denis-medium"


def test_a_voice_cannot_change_while_its_dub_runs(app: App) -> None:
    start(app)

    with pytest.raises(ValueError, match="Stop"):
        app.choose_voice("ru", "ru_RU-dmitri-medium")


@pytest.mark.parametrize("key", ["ru_RU-denis-medium", "de_DE-karlsson-low", "nobody"])
def test_a_voice_not_downloaded_or_of_another_language_is_refused(app: App, key: str) -> None:
    with pytest.raises(ValueError):
        app.choose_voice("ru", key)


def test_the_first_voice_of_a_language_is_chosen_for_its_dub(app: App) -> None:
    app.add_dub("de")

    app.download_voice("de_DE-karlsson-low")
    wait_until(lambda: voice(app, "de_DE-karlsson-low")["installed"])

    wait_until(lambda: dub(app, "de")["voice"] == "de_DE-karlsson-low")


def test_a_voice_that_a_new_release_replaced_is_downloaded_again(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    app = open_app(engine, site, tmp_path, voice=b"an older version")

    app.start("ru")
    assert "Voice" in dub(app)["error"]
    assert engine.started == []

    app.download_voice("ru_RU-dmitri-medium")
    wait_until(lambda: voice(app, "ru_RU-dmitri-medium")["installed"])
    start(app)


def test_an_uninstalled_voice_is_gone_from_the_disk(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    app = open_app(engine, site, tmp_path)
    app.download_voice("ru_RU-denis-medium")
    wait_until(lambda: app.state()["downloads"] == {})

    app.uninstall_voice("ru_RU-denis-medium")

    assert not voice(app, "ru_RU-denis-medium")["installed"]
    assert sorted(file.name for file in (tmp_path / "voices").iterdir()) == [
        "ru_RU-dmitri-medium.onnx",
        "ru_RU-dmitri-medium.onnx.json",
    ]


def test_a_voice_chosen_for_a_dub_is_not_uninstalled(app: App) -> None:
    with pytest.raises(ValueError, match="Russian"):
        app.uninstall_voice("ru_RU-dmitri-medium")

    assert voice(app, "ru_RU-dmitri-medium")["installed"]


def test_nothing_runs_before_the_setup_is_done(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    site.set_up = False
    app = open_app(engine, site, tmp_path)

    app.start("ru")

    assert "setup" in dub(app)["error"]
    assert engine.started == []
    assert engine.opened == []

    site.set_up = True
    app.open_port()
    start(app)
    assert engine.opened == [8890]


def test_the_setup_gets_the_voices_of_the_dubs(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    (tmp_path / "settings.json").write_text('{"dubs": {"ru": "ru_RU-denis-medium"}}')
    app = open_app(engine, site, tmp_path)
    app.start("ru")
    assert "Voice" in dub(app)["error"]

    app.download_missing_voices()

    wait_until(lambda: voice(app, "ru_RU-denis-medium")["installed"])


def test_a_slash_after_the_ollama_address_does_no_harm(app: App) -> None:
    app.save_settings({"ollama_url": "http://10.0.0.5:11434/"})

    assert app.ollama()[0] == "http://10.0.0.5:11434"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("settings.json", '{"srt_port": 90'),
        ("settings.json", "[]"),
        ("terms.json", '[{"source": '),
        ("terms.json", '{"a": 1}'),
        ("terms.json", "[{}]"),
        ("terms.json", '["x"]'),
        ("terms.json", '[{"source": "x", "variants": null}]'),
    ],
)
def test_a_damaged_file_is_set_aside_and_named(
    engine: FakeEngine, site: FakeSite, tmp_path: Path, name: str, content: str
) -> None:
    (tmp_path / name).write_text(content)

    app = open_app(engine, site, tmp_path)

    assert (tmp_path / f"{name}.broken").read_text() == content
    [problem] = app.state()["problems"]
    assert name in problem

    # Nothing that goes well afterwards makes it disappear unread.
    app.open_port()
    app.on_utterance(utterance())
    assert app.state()["problems"] == [problem]


def test_failing_speech_recognition_is_shown_until_it_works_again(app: App) -> None:
    app.on_failure("Speech recognition failed: out of memory")
    assert app.state()["problems"] == ["Speech recognition failed: out of memory"]

    app.on_utterance(utterance(1))
    assert app.state()["problems"] == []


def test_a_port_that_is_taken_is_shown_until_another_one_opens(
    app: App, engine: FakeEngine
) -> None:
    engine.open_fails_with = RuntimeError("The port is taken")
    app.save_settings({"srt_port": 9000})
    app.on_utterance(utterance())
    assert app.state()["problems"] == ["The port is taken"]

    engine.open_fails_with = None
    app.save_settings({"srt_port": 9001})
    assert app.state()["problems"] == []


def test_a_dub_that_starts_shows_that_the_port_is_free_again(
    engine: FakeEngine, site: FakeSite, tmp_path: Path
) -> None:
    engine.open_fails_with = RuntimeError("The port is taken")
    app = open_app(engine, site, tmp_path)
    assert app.state()["problems"] == ["The port is taken"]

    start(app)

    assert app.state()["problems"] == []


def test_a_term_list_that_cannot_be_saved_is_not_used(app: App, tmp_path: Path) -> None:
    app.save_terms([SADHANA])
    # In the way of the file rodnoy writes first.
    (tmp_path / "terms.json.new").mkdir()

    with pytest.raises(OSError):
        app.save_terms([])

    assert [term["source"] for term in app.term_list()] == ["sadhana"]
    assert len(json.loads((tmp_path / "terms.json").read_text(encoding="utf-8"))) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"duck_down_ms": -1},
        {"duck_full_db": 1},
        {"duck_full_db": None},
        {"duck_reduced_db": -3},
        {"srt_port": 9000},
    ],
)
def test_wrong_ducking_is_refused(app: App, changes: dict[str, object]) -> None:
    before = app.state()["settings"]

    with pytest.raises(ValueError):
        app.set_ducking(changes)

    assert app.state()["settings"] == before
