"""Moves a Term list between PCs as a CSV file, which Excel can edit."""

import csv
import io
from collections.abc import Sequence

from rodnoy.languages import LANGUAGES
from rodnoy.terms import Term

_TERM = "term"
_VARIANTS = "variants"
_PRONUNCIATION = " pronunciation"


def write_csv(terms: Sequence[Term]) -> str:
    languages = sorted({language for term in terms for language in term.spellings})
    spoken = {language for term in terms for language in term.pronunciations}
    columns = [_TERM, _VARIANTS]
    for language in sorted({*languages, *spoken}):
        columns.append(language)
        if language in spoken:
            columns.append(language + _PRONUNCIATION)
    file = io.StringIO(newline="")
    writer = csv.DictWriter(file, columns, restval="")
    writer.writeheader()
    for term in terms:
        pronunciations = {key + _PRONUNCIATION: text for key, text in term.pronunciations.items()}
        writer.writerow(
            {
                _TERM: term.source,
                _VARIANTS: "; ".join(term.variants),
                **term.spellings,
                **pronunciations,
            }
        )
    return file.getvalue()


def read_csv(text: str) -> list[Term]:
    text = text.removeprefix("\ufeff")
    header = text.partition("\n")[0]
    # Excel separates with semicolons where a comma is the decimal sign.
    rows = csv.DictReader(io.StringIO(text), delimiter=";" if ";" in header else ",")
    columns = [column.strip() for column in rows.fieldnames or ()]
    if _TERM not in columns:
        raise ValueError(f"This is not a Term list: it has no column named “{_TERM}”")
    for column in columns:
        if column.removesuffix(_PRONUNCIATION) not in {_TERM, _VARIANTS, "", *LANGUAGES}:
            raise ValueError(f"“{column}” is not a language code such as ru or de")
    rows.fieldnames = columns
    terms = [_term({column: (row.get(column) or "").strip() for column in columns}) for row in rows]
    return [term for term in terms if term.source]


def _term(row: dict[str, str]) -> Term:
    return Term(
        source=row[_TERM],
        variants=tuple(
            variant.strip() for variant in row.get(_VARIANTS, "").split(";") if variant.strip()
        ),
        spellings={column: text for column, text in row.items() if column in LANGUAGES and text},
        pronunciations={
            column.removesuffix(_PRONUNCIATION): text
            for column, text in row.items()
            if column.endswith(_PRONUNCIATION) and text
        },
    )
