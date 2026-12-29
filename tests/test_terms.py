import pytest

from rodnoy.terms import Term, TermList

MAHAMUDRA = Term(
    source="Shambhavi Mahamudra",
    variants=("Shambavi Maha Mudra", "Shambhavi Maha Mudra"),
    spellings={"ru": "Шамбхави Махамудра"},
)
SADHANA = Term(source="sadhana", variants=("sadna",), spellings={"ru": "садхана"})
TERMS = TermList((MAHAMUDRA, SADHANA))


def test_a_variant_becomes_the_term() -> None:
    assert (
        TERMS.correct("Today, shambavi maha mudra is taught.")
        == "Today, Shambhavi Mahamudra is taught."
    )


def test_a_variant_inside_another_word_is_left_alone() -> None:
    assert TERMS.correct("sadnas and sadna") == "sadnas and sadhana"


def test_a_variant_split_by_punctuation_or_spaces_is_found() -> None:
    assert TERMS.correct("Shambavi  Maha-Mudra") == "Shambhavi Mahamudra"


def test_terms_spoken_in_a_phrase_are_found_whatever_their_case() -> None:
    assert TERMS.spoken_in("Your Sadhana matters") == [SADHANA]


def test_a_listed_spelling_may_take_a_grammatical_ending() -> None:
    assert TERMS.missing("Learn Shambhavi Mahamudra", "Изучите Шамбхави Махамудру", "ru") == []


def test_a_term_spelled_another_way_is_missing() -> None:
    assert TERMS.missing("Learn Shambhavi Mahamudra", "Изучите Шамбави Маха Мудру", "ru") == [
        MAHAMUDRA
    ]


def test_a_term_without_a_spelling_for_the_language_is_never_missing() -> None:
    assert TERMS.missing("Your sadhana", "Dein Weg", "de") == []


def test_a_short_spelling_must_match_whole_words() -> None:
    om = TermList((Term(source="Aum", spellings={"ru": "Аум"}),))

    assert om.missing("Chant Aum", "Пойте Аум", "ru") == []
    assert om.missing("Chant Aum", "Возьмите паузу", "ru") != []


HINTED = TermList(
    (
        Term(
            source="Shambhavi Mahamudra",
            spellings={"ru": "Шамбхави Махамудра"},
            pronunciations={"ru": "Шаамбхави Махаамудра"},
        ),
        Term(source="Aum", spellings={"ru": "Аум"}, pronunciations={"ru": "Аумм"}),
    )
)


def test_a_pronunciation_hint_replaces_the_spelling_for_the_voice() -> None:
    assert (
        HINTED.pronounce("Это Шамбхави Махамудра, Аум!", "ru") == "Это Шаамбхави Махаамудра, Аумм!"
    )


def test_a_pronunciation_hint_keeps_the_grammatical_ending() -> None:
    assert HINTED.pronounce("Изучите Шамбхави Махамудру.", "ru") == "Изучите Шаамбхави Махаамудру."


def test_a_term_without_a_hint_is_spoken_as_spelled() -> None:
    assert TERMS.pronounce("Ваша садхана", "ru") == "Ваша садхана"


@pytest.mark.parametrize("form", ["Шива", "Шиве", "Шивой"])
def test_a_four_letter_spelling_may_take_an_ending(form: str) -> None:
    shiva = TermList((Term(source="Shiva", spellings={"ru": "Шива"}),))

    assert shiva.missing("Shiva", f"О {form}.", "ru") == []


def test_a_four_letter_spelling_does_not_match_an_unrelated_word() -> None:
    yoga = TermList((Term(source="yoga", spellings={"ru": "йога"}),))

    assert yoga.missing("yoga", "Ешьте йогурт.", "ru") != []


def test_a_letter_that_only_looks_the_same_in_another_case_is_no_error() -> None:
    shiva = TermList((Term(source="Shiva", variants=("siva",)),))

    assert shiva.correct("sıva and siva").endswith("and Shiva")


def test_terms_are_found_in_text_without_spaces() -> None:
    yoga = TermList(
        (
            Term(
                source="瑜伽",
                variants=("鱼家",),
                spellings={"ja": "瑜伽"},
                pronunciations={"ja": "ヨガ"},
            ),
        )
    )

    assert yoga.correct("今天的鱼家课") == "今天的瑜伽课"
    assert len(yoga.spoken_in("今天的瑜伽课")) == 1
    assert yoga.pronounce("今日の瑜伽です", "ja") == "今日のヨガです"
