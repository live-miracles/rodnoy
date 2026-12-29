import numpy as np

from rodnoy.timeline import Speech, Timeline

RATE = 1000


def speech(name: str, seconds: float = 2.0, ended_at: float = 0.0) -> Speech:
    audio = np.full(round(seconds * RATE), 100, dtype=np.int16)
    return Speech(phrase=1, text=name, audio=audio, ended_at=ended_at)


def play(timeline: Timeline, start: float, seconds: float) -> list[tuple[float, bool, str]]:
    """Pull tenths of a second; return (time, whether it is voiced, text shown) for each."""
    blocks = []
    for tenth in range(round(seconds * 10)):
        now = start + tenth / 10
        block = timeline.next(100, now)
        assert len(block.audio) == 100
        blocks.append((now, bool(block.audio.any()), block.text))
    return blocks


def test_silence_goes_on_when_nothing_is_said() -> None:
    blocks = play(Timeline(RATE), start=0, seconds=60)

    assert len(blocks) == 600
    assert not any(voiced for _, voiced, _ in blocks)


def test_a_phrase_is_spoken_whole_and_then_silence_returns() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("one", seconds=1.05))

    voiced = [voiced for _, voiced, _ in play(timeline, start=0, seconds=3)]

    assert voiced == [True] * 11 + [False] * 19


def test_the_picture_shows_the_phrase_being_spoken() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("one"))
    timeline.add(speech("two"))

    blocks = play(timeline, start=0, seconds=5)

    assert blocks[10][2] == "one"
    assert blocks[30][2] == "two"


def test_the_text_stays_a_moment_after_the_phrase_and_then_clears() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("one", seconds=1))

    blocks = play(timeline, start=0, seconds=10)

    assert blocks[15][2] == "one"
    assert blocks[-1][2] == ""


def test_the_delay_is_from_the_end_of_the_source_phrase_to_the_start_of_the_dub() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("one", ended_at=10.0))

    block = timeline.next(100, now=12.5)

    assert block.started is not None
    assert block.started.text == "one"
    assert block.delay == 2.5


def test_the_dub_speaks_faster_the_further_it_falls_behind() -> None:
    timeline = Timeline(RATE)
    speeds = [timeline.speed()]
    for name in ("one", "two", "three"):
        timeline.add(speech(name, seconds=1.5))
        speeds.append(timeline.speed())

    assert speeds[0] == 1.0
    assert speeds == sorted(speeds)
    assert speeds[-1] == 1.2


def test_a_phrase_that_is_too_late_is_skipped_for_a_newer_one() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("old", ended_at=0))
    timeline.add(speech("new", ended_at=7))

    block = timeline.next(100, now=8)

    assert block.text == "new"
    assert [skipped.text for skipped in block.skipped] == ["old"]


def test_a_late_phrase_is_still_spoken_when_nothing_newer_waits() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("only", ended_at=0))

    assert timeline.next(100, now=20).text == "only"
