import numpy as np
import pytest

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
    assert speeds[-1] == 1.3


def test_a_late_phrase_is_spoken_before_a_newer_one() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("old", ended_at=0))
    timeline.add(speech("new", ended_at=27))

    texts = [text for _, _, text in play(timeline, start=30, seconds=5)]

    assert texts[0] == "old"
    assert texts[-1] == "new"


def test_phrases_that_follow_each_other_have_a_short_gap_between_them() -> None:
    timeline = Timeline(RATE)
    timeline.add(speech("one", seconds=1))
    timeline.add(speech("two", seconds=1))

    voiced = [voiced for _, voiced, _ in play(timeline, start=0, seconds=3)]

    gap = voiced[10:].index(True)
    assert 2 <= gap <= 4
    assert voiced == [True] * 10 + [False] * gap + [True] * 10 + [False] * (10 - gap)


def dub_nonstop_speech(longer_by: float) -> tuple[list[float], int]:
    """Two minutes of 8 s phrases without a pause; return each delay and how many were added."""
    timeline = Timeline(RATE)
    delays: list[float] = []
    added = 0
    for tenth in range(1400):
        now = tenth / 10
        # Each phrase is ready to be spoken 2.5 s after the speaker ended it.
        if 105 <= tenth < 1200 and (tenth - 105) % 80 == 0:
            seconds = 8 * longer_by / timeline.speed()
            timeline.add(speech("phrase", seconds, ended_at=now - 2.5))
            added += 1
        block = timeline.next(100, now)
        if block.started:
            delays.append(block.delay)
    return delays, added


@pytest.mark.parametrize(("longer_by", "longest_delay"), [(1.1, 5), (1.3, 10)])
def test_nonstop_speech_that_gets_longer_in_translation_is_spoken_whole(
    longer_by: float, longest_delay: float
) -> None:
    delays, added = dub_nonstop_speech(longer_by)

    assert len(delays) == added
    assert max(delays) <= longest_delay


def test_a_dub_on_a_slow_pc_is_late_but_never_silent() -> None:
    timeline = Timeline(RATE)
    spoken = 0
    for start in (20, 30, 40):
        timeline.add(speech("late", seconds=2, ended_at=start - 9))
        spoken += sum(voiced for _, voiced, _ in play(timeline, start, 5))

    assert spoken == 60
