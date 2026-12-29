"""Keeps the Term list between runs."""

from pathlib import Path

from rodnoy.storage import read_json, write_json
from rodnoy.terms import Term, TermList


def load_terms(path: Path) -> TermList:
    saved = read_json(path)
    if not isinstance(saved, list):
        return TermList()
    return TermList(
        [
            Term(
                source=str(entry["source"]),
                variants=tuple(map(str, entry.get("variants", []))),
                spellings=_by_language(entry.get("spellings")),
                pronunciations=_by_language(entry.get("pronunciations")),
            )
            for entry in saved
        ]
    )


def save_terms(path: Path, terms: TermList) -> None:
    write_json(
        path,
        [
            {
                "source": term.source,
                "variants": list(term.variants),
                "spellings": dict(term.spellings),
                "pronunciations": dict(term.pronunciations),
            }
            for term in terms.terms
        ],
    )


def _by_language(saved: object) -> dict[str, str]:
    if not isinstance(saved, dict):
        return {}
    return {str(language): str(text) for language, text in saved.items()}
