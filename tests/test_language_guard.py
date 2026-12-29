from rodnoy.language_guard import Heard, LanguageGuard


def heard(language: str, seconds: float = 3.0, confidence: float = 0.95) -> Heard:
    return Heard(language=language, confidence=confidence, seconds=seconds)


def test_the_source_language_is_translated() -> None:
    assert LanguageGuard("en").allows(heard("en"))


def test_another_language_is_dropped_by_default_however_long() -> None:
    guard = LanguageGuard("en")

    assert not any(guard.allows(heard("ta", seconds=8)) for _ in range(5))


def test_a_phrase_whisper_is_unsure_about_is_dropped() -> None:
    # Music and chanting come out as a low-confidence guess at some language.
    assert not LanguageGuard("en").allows(heard("en", confidence=0.3))


def test_when_allowed_another_language_is_translated_after_several_seconds() -> None:
    guard = LanguageGuard("en", translate_others=True)

    assert [guard.allows(heard("hi", seconds=3)) for _ in range(4)] == [False, False, True, True]


def test_a_single_word_does_not_flip_the_language() -> None:
    guard = LanguageGuard("en", translate_others=True)

    assert not guard.allows(heard("hi", seconds=1))
    assert guard.allows(heard("en"))
    assert not guard.allows(heard("hi", seconds=6))


def test_the_source_language_is_translated_at_once_after_another_language() -> None:
    guard = LanguageGuard("en", translate_others=True)
    for _ in range(4):
        guard.allows(heard("hi", seconds=3))

    assert guard.allows(heard("en", seconds=1))


def test_two_other_languages_do_not_add_up() -> None:
    guard = LanguageGuard("en", translate_others=True)

    assert not guard.allows(heard("hi", seconds=5))
    assert not guard.allows(heard("ta", seconds=5))
