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


def dub_nonstop_speech(longer_by: float) -> tuple[list[float], int]:
    """Two minutes of 8 s phrases without a pause; return each delay and how many were left out."""
    timeline = Timeline(RATE)
    delays: list[float] = []
    left_out = 0
    for tenth in range(1200):
        now = tenth / 10
        # Each phrase is ready to be spoken 2.5 s after the speaker ended it.
        if tenth >= 105 and (tenth - 105) % 80 == 0:
            seconds = 8 * longer_by / timeline.speed()
            timeline.add(speech("phrase", seconds, ended_at=now - 2.5))
        block = timeline.next(100, now)
        left_out += len(block.skipped)
        if block.started:
            delays.append(block.delay)
    return delays, left_out


def test_nonstop_speech_that_gets_longer_in_translation_stays_within_five_seconds() -> None:
    delays, left_out = dub_nonstop_speech(longer_by=1.2)

    assert max(delays) <= 5
    assert left_out == 0


def test_speech_too_long_to_keep_up_with_loses_a_phrase_rather_than_falling_behind() -> None:
    delays, left_out = dub_nonstop_speech(longer_by=1.3)

    assert max(delays) <= 5
    assert 0 < left_out < len(delays) / 2


def test_a_dub_on_a_slow_pc_is_late_but_never_silent() -> None:
    timeline = Timeline(RATE)
    spoken = 0
    for start in (20, 30, 40):
        timeline.add(speech("late", seconds=2, ended_at=start - 9))
        spoken += sum(voiced for _, voiced, _ in play(timeline, start, 5))

    assert spoken == 60
