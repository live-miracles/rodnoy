import time
from collections.abc import Callable, Iterator
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from typing import override

import numpy as np
import pytest
from fake_ollama import FakeOllama

from rodnoy import listener
from rodnoy.dub import DubEvent, Skipped, Spoken, Translated
from rodnoy.engine import Engine, Programs
from rodnoy.language_guard import Heard
from rodnoy.listener import Utterance
from rodnoy.mediamtx import MediaMtx
from rodnoy.phrases import WINDOW, Audio
from rodnoy.player import FilePlayer
from rodnoy.recognise import Recogniser, SpeechDetector
from rodnoy.sender import Sender
from rodnoy.settings import Settings
from rodnoy.source import SourceReader
from rodnoy.terms import TermList
from rodnoy.timeline import Block, Samples
from rodnoy.voice import Voice


class FakeMediaMtx(MediaMtx):
    def __init__(self, srt_port: int) -> None:
        self.srt_port = srt_port
        self.closed = False
        self.live_source = False

    @override
    def is_published(self, path: str) -> bool:
        return self.live_source

    @override
    def listen_url(self, path: str) -> str:
        return f"http://{self.srt_port}/{path}"

    @override
    def close(self) -> None:
        self.closed = True


class FakeSource(SourceReader):
    def __init__(self) -> None:
        self.connected = True
        self._sound: SimpleQueue[Audio | None] = SimpleQueue()

    def say_something(self) -> None:
        for loudness in [1.0] * 10 + [0.0] * 20:
            self._sound.put(np.full(WINDOW, loudness, dtype=np.float32))

    @override
    def windows(self) -> Iterator[Audio]:
        while (window := self._sound.get()) is not None:
            yield window

    @override
    def close(self) -> None:
        self._sound.put(None)


class FakeSpeechDetector(SpeechDetector):
    def __init__(self) -> None:
        pass

    @override
    def probability(self, window: Audio) -> float:
        return float(window[0])


class FakeRecogniser(Recogniser):
    """Hears the phrases one, two, three and so on."""

    def __init__(self) -> None:
        self._heard = 0

    @override
    def recognise(self, audio: Audio, terms: TermList, allows: Callable[[Heard], bool]) -> str:
        self._heard += 1
        return f"Phrase {self._heard}." if allows(Heard("en", 1.0, 1.0)) else ""


class FakeVoice(Voice):
    def __init__(self, log: list[str]) -> None:
        self.sample_rate = 1000
        self.speaking = Event()
        self.may_speak = Event()
        self.may_speak.set()
        self._log = log

    @override
    def speak(self, text: str, speed: float) -> Samples:
        self.speaking.set()
        self.may_speak.wait(5)
        return np.ones(40, dtype=np.int16)

    @override
    def close(self) -> None:
        self._log.append("voice closed")


class FakeSender(Sender):
    """Reads the Dub only when the test says so."""

    def __init__(self, read: Callable[[int], Block], log: list[str]) -> None:
        self.connected = True
        self.read = read
        self.closing = Event()
        self.may_close = Event()
        self.may_close.set()
        self._log = log

    @override
    def close(self) -> None:
        self.closing.set()
        self.may_close.wait(5)
        self._log.append("sender closed")


class FakePlayer(FilePlayer):
    def __init__(self, file: Path, url: str) -> None:
        self.file, self.url = file, url
        self.closed = False

    @property
    @override
    def playing(self) -> bool:
        return not self.closed

    @override
    def close(self) -> None:
        self.closed = True


class FakePrograms(Programs):
    def __init__(self) -> None:
        self.log: list[str] = []
        # What cannot be made, by the name of its method.
        self.fails: set[str] = set()
        self.servers: list[FakeMediaMtx] = []
        self.the_source = FakeSource()
        self.voices: list[FakeVoice] = []
        self.senders: dict[str, FakeSender] = {}
        self.players: list[FakePlayer] = []

    @override
    def player(self, file: Path, url: str) -> FilePlayer:
        self.players.append(FakePlayer(file, url))
        return self.players[-1]

    def _check(self, name: str) -> None:
        if name in self.fails:
            raise OSError(f"no {name}")

    @override
    def mediamtx(self, srt_port: int) -> MediaMtx:
        self.servers.append(FakeMediaMtx(srt_port))
        return self.servers[-1]

    @override
    def source(self, url: str) -> SourceReader:
        self.the_source = FakeSource()
        return self.the_source

    @override
    def speech_detector(self) -> SpeechDetector:
        self._check("speech_detector")
        return FakeSpeechDetector()

    @override
    def recogniser(self) -> Recogniser:
        self._check("recogniser")
        return FakeRecogniser()

    @override
    def voice(self, key: str) -> Voice:
        self._check("voice")
        self.voices.append(FakeVoice(self.log))
        return self.voices[-1]

    @override
    def sender(
        self, url: str, language: str, sample_rate: int, read: Callable[[int], Block]
    ) -> Sender:
        self._check("sender")
        self.senders[language] = FakeSender(read, self.log)
        return self.senders[language]


class Show:
    """An Engine with everything around it, and what it reported."""

    def __init__(self, ollama: FakeOllama) -> None:
        self.ollama = ollama
        self.programs = FakePrograms()
        self.utterances: list[Utterance] = []
        self.events: list[tuple[str, DubEvent]] = []
        self.failures: list[str] = []
        self.engine = Engine(
            self.programs,
            TermList,
            self.utterances.append,
            lambda language, event: self.events.append((language, event)),
            self.failures.append,
        )

    def start(self, language: str = "ru", *replies: str) -> None:
        # Loading the model takes the first reply.
        self.ollama.replies = ["loaded", *replies]
        self.engine.start(language, "a Voice", Settings(ollama_url=self.ollama.url))

    def say_something(self) -> None:
        self.programs.the_source.say_something()

    def of_type[Event](self, kind: type[Event]) -> list[Event]:
        return [event for _, event in list(self.events) if isinstance(event, kind)]

    def model_is_released(self) -> bool:
        return bool(self.ollama.requests[-1]["keep_alive"] == "5m")


@pytest.fixture
def show() -> Iterator[Show]:
    ollama = FakeOllama()
    show = Show(ollama)
    yield show
    show.engine.close()
    ollama.close()


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def in_background(action: Callable[[], None]) -> Thread:
    thread = Thread(target=action, daemon=True)
    thread.start()
    return thread


def test_what_the_speaker_says_is_translated_and_spoken(show: Show) -> None:
    show.start("ru", "Фраза.")

    show.say_something()
    wait_until(lambda: show.of_type(Translated) != [])
    block = show.programs.senders["ru"].read(40)

    assert show.utterances[0].text == "Phrase 1."
    assert block.audio.any()
    assert block.text == "Фраза."
    assert [spoken.phrase for spoken in show.of_type(Spoken)] == [show.utterances[0].number]


def test_every_dub_hears_the_same_phrase(show: Show) -> None:
    show.start("ru")
    show.start("de", "One.", "Another.")

    show.say_something()
    wait_until(lambda: len(show.of_type(Translated)) == 2)

    assert {language for language, _ in show.events} == {"ru", "de"}
    assert len(show.utterances) == 1


def test_a_phrase_that_fails_is_left_out_and_the_next_one_is_dubbed(show: Show) -> None:
    show.start("ru", "", "Фраза.")

    show.say_something()
    show.say_something()
    wait_until(lambda: show.of_type(Translated) != [])

    assert [skipped.text for skipped in show.of_type(Skipped)] == ["Phrase 1."]
    assert show.of_type(Translated)[0].utterance.text == "Phrase 2."


def test_a_phrase_that_waits_when_its_dub_stops_is_left_out(show: Show) -> None:
    show.start("ru", "Фраза.")
    show.say_something()
    wait_until(lambda: show.of_type(Translated) != [])

    show.engine.stop("ru")

    assert [skipped.reason for skipped in show.of_type(Skipped)] == ["the Dub was stopped"]


def test_a_phrase_the_voice_finishes_after_the_stop_is_left_out(show: Show) -> None:
    show.start("ru", "Фраза.")
    [voice] = show.programs.voices
    voice.may_speak.clear()
    show.say_something()
    assert voice.speaking.wait(5)

    stopping = in_background(lambda: show.engine.stop("ru"))
    wait_until(lambda: "sender closed" in show.programs.log)
    voice.may_speak.set()
    stopping.join(5)

    assert [skipped.reason for skipped in show.of_type(Skipped)] == ["the Dub was stopped"]


def test_vmix_sees_that_a_dub_stops_before_its_voice_closes(show: Show) -> None:
    show.start()

    show.engine.stop("ru")

    assert show.programs.log == ["sender closed", "voice closed"]
    assert not show.engine.dub_is_live("ru")
    assert not show.engine.source_is_live()


def test_a_sent_source_is_live_before_any_dub_reads_it(show: Show) -> None:
    show.engine.open(Settings().srt_port)
    assert not show.engine.source_is_live()

    show.programs.servers[0].live_source = True

    assert show.engine.source_is_live()


def test_only_the_last_dub_releases_the_translation_model(show: Show) -> None:
    show.start("ru")
    show.start("de")

    show.engine.stop("ru")
    assert not show.model_is_released()

    show.engine.stop("de")
    assert show.model_is_released()


@pytest.mark.parametrize("missing", ["recogniser", "sender"])
def test_a_failed_start_leaves_nothing_running(show: Show, missing: str) -> None:
    show.programs.fails = {missing}

    with pytest.raises(OSError, match=missing):
        show.start()

    assert show.programs.log == ["voice closed"]
    assert show.model_is_released()

    show.programs.fails = set()
    show.start()
    assert show.engine.dub_is_live("ru")


def test_a_voice_that_does_not_start_releases_the_translation_model(show: Show) -> None:
    show.programs.fails = {"voice"}

    with pytest.raises(OSError, match="voice"):
        show.start()

    assert show.model_is_released()


def test_a_failed_start_leaves_the_translation_model_to_the_dub_that_runs(show: Show) -> None:
    show.start("ru")
    show.programs.fails = {"voice"}

    with pytest.raises(OSError, match="voice"):
        show.start("de")

    assert not show.model_is_released()


def test_a_dub_still_stops_when_rodnoy_cannot_listen(show: Show) -> None:
    show.programs.fails = {"speech_detector"}
    show.start()
    wait_until(lambda: show.failures != [])
    assert "no speech_detector" in show.failures[0]

    stopping = in_background(lambda: show.engine.stop("ru"))
    stopping.join(5)

    assert not stopping.is_alive()


def test_rodnoy_listens_again_after_a_failure(show: Show, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listener, "_RETRY_SECONDS", 0.01)
    show.programs.fails = {"speech_detector"}
    show.start("ru", "Фраза.")
    wait_until(lambda: show.failures != [])

    show.programs.fails = set()
    show.say_something()

    wait_until(lambda: show.of_type(Translated) != [])


def test_closing_waits_for_a_dub_that_is_stopping(show: Show) -> None:
    show.start()
    sender = show.programs.senders["ru"]
    sender.may_close.clear()
    in_background(lambda: show.engine.stop("ru"))
    assert sender.closing.wait(5)

    closing = in_background(show.engine.close)
    closing.join(0.1)
    assert closing.is_alive()

    sender.may_close.set()
    closing.join(5)
    assert show.model_is_released()
    assert show.programs.servers[0].closed


def test_only_another_port_restarts_the_srt_server(show: Show) -> None:
    show.engine.open(8890)
    show.engine.open(8890)
    assert len(show.programs.servers) == 1

    show.engine.open(9000)

    assert [(server.srt_port, server.closed) for server in show.programs.servers] == [
        (8890, True),
        (9000, False),
    ]


def test_listening_follows_the_server_to_another_port(show: Show) -> None:
    assert show.engine.listen_url("ru") == ""

    show.engine.open(8890)
    show.engine.open(9000)

    assert show.engine.listen_url("ru") == "http://9000/ru"


def test_a_file_is_sent_as_the_source(show: Show) -> None:
    show.engine.open(8890)

    show.engine.play_file(Path("talk.wav"))

    [player] = show.programs.players
    assert player.file == Path("talk.wav")
    assert "publish:source" in player.url
    assert show.engine.file_is_playing()


def test_a_file_is_not_played_over_a_live_source(show: Show) -> None:
    show.engine.open(8890)
    show.programs.servers[0].live_source = True

    with pytest.raises(ValueError, match="live Source"):
        show.engine.play_file(Path("talk.wav"))

    assert show.programs.players == []


@pytest.mark.parametrize("ending", ["stop_file", "close", "another port"])
def test_a_played_file_is_stopped(show: Show, ending: str) -> None:
    show.engine.open(8890)
    show.engine.play_file(Path("talk.wav"))

    if ending == "another port":
        show.engine.open(9000)
    else:
        getattr(show.engine, ending)()

    assert show.programs.players[0].closed
    assert not show.engine.file_is_playing()
