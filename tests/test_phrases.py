import numpy as np

from rodnoy.phrases import WINDOW, Phrase, PhraseCutter

SPEECH = 0.9
QUIET = 0.05
# One window is 32 ms, so 10 windows are 0.32 s.


def feed(cutter: PhraseCutter, *runs: tuple[float, int]) -> list[Phrase]:
    """Feed runs of (speech probability, number of windows) and collect the phrases."""
    phrases = []
    for probability, windows in runs:
        for _ in range(windows):
            phrase = cutter.feed(np.full(WINDOW, probability, dtype=np.float32), probability)
            if phrase:
                phrases.append(phrase)
    return phrases


def test_a_pause_ends_the_phrase() -> None:
    phrases = feed(PhraseCutter(), (QUIET, 20), (SPEECH, 50), (QUIET, 30))

    assert len(phrases) == 1


def test_a_phrase_keeps_a_little_audio_before_the_speech() -> None:
    [phrase] = feed(PhraseCutter(), (QUIET, 20), (SPEECH, 50), (QUIET, 30))

    assert phrase.audio[0] == np.float32(QUIET)
    assert 19 * 0.032 > phrase.start > 0.2


def test_the_phrase_end_is_where_the_speech_stopped() -> None:
    [phrase] = feed(PhraseCutter(), (QUIET, 20), (SPEECH, 50), (QUIET, 30))

    assert abs(phrase.end - 70 * 0.032) < 0.001


def test_a_gap_between_words_does_not_cut() -> None:
    phrases = feed(PhraseCutter(), (SPEECH, 30), (QUIET, 5), (SPEECH, 30), (QUIET, 30))

    assert len(phrases) == 1


def test_a_click_is_not_a_phrase() -> None:
    assert feed(PhraseCutter(), (QUIET, 20), (SPEECH, 3), (QUIET, 30)) == []


def test_speech_without_a_pause_is_cut_and_loses_nothing() -> None:
    # 25 s of speech with no pause at all, then a pause.
    phrases = feed(PhraseCutter(), (SPEECH, 781), (QUIET, 30))

    assert len(phrases) >= 3
    assert all(phrase.end - phrase.start <= 8.1 for phrase in phrases)
    spoken = sum(int((phrase.audio == np.float32(SPEECH)).sum()) for phrase in phrases)
    assert spoken == 781 * 512


def test_a_long_phrase_is_cut_at_its_quietest_recent_moment() -> None:
    # A short dip at 6.4 s, too short to be a pause, in speech that then runs past the limit.
    phrases = feed(PhraseCutter(), (SPEECH, 200), (0.3, 3), (SPEECH, 100), (QUIET, 30))

    assert len(phrases) == 2
    assert abs(phrases[0].end - 201 * 0.032) < 0.1
