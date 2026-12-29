import pytest

from rodnoy.terms import Term
from rodnoy.terms_csv import read_csv, write_csv

MAHAMUDRA = Term(
    source="Shambhavi Mahamudra",
    variants=("Shambavi Maha Mudra", "Shambhavi, Maha Mudra"),
    spellings={"ru": "Шамбхави Махамудра", "de": "Shambhavi Mahamudra"},
    pronunciations={"ru": "Шаамбхави Махаамудра"},
)


def test_a_list_is_written_with_a_column_per_language() -> None:
    assert write_csv([MAHAMUDRA]).splitlines() == [
        "term,variants,de,ru,ru pronunciation",
        'Shambhavi Mahamudra,"Shambavi Maha Mudra; Shambhavi, Maha Mudra",'
        "Shambhavi Mahamudra,Шамбхави Махамудра,Шаамбхави Махаамудра",
    ]


def test_a_written_list_reads_back_the_same() -> None:
    terms = [MAHAMUDRA, Term(source="sadhana")]

    assert read_csv(write_csv(terms)) == terms


def test_a_file_saved_by_excel_is_read() -> None:
    # Excel adds a byte order mark, and semicolons where a comma is the decimal sign.
    assert read_csv("\ufeffterm;ru\r\nsadhana;садхана\r\n") == [
        Term(source="sadhana", spellings={"ru": "садхана"})
    ]


def test_rows_without_a_term_are_left_out() -> None:
    assert read_csv("term,ru\n,\nAum,Аум\n") == [Term(source="Aum", spellings={"ru": "Аум"})]


def test_a_file_that_is_not_a_term_list_is_refused() -> None:
    with pytest.raises(ValueError, match="term"):
        read_csv("name,phone\nAnna,123\n")


def test_an_unknown_language_column_is_refused() -> None:
    with pytest.raises(ValueError, match="russian"):
        read_csv("term,russian\nAum,Аум\n")
