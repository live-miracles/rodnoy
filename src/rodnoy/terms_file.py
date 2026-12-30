"""Keeps the Term list between runs, as JSON."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from rodnoy.storage import read_json, write_json
from rodnoy.terms import Term, TermList


def load_terms(path: Path) -> TermList:
    """The saved Term list. Raises ValueError if the file holds anything else."""
    saved = read_json(path)
    if saved is None:
        return TermList()
    if not isinstance(saved, list):
        raise ValueError(f"{path.name} holds no Term list")
    try:
        return TermList([to_term(entry) for entry in saved])
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"{path.name} holds no Term list") from error


def save_terms(path: Path, terms: TermList) -> None:
    write_json(path, [from_term(term) for term in terms.terms])


def from_term(term: Term) -> dict[str, Any]:
    return {
        "source": term.source,
        "variants": list(term.variants),
        "spellings": dict(term.spellings),
        "pronunciations": dict(term.pronunciations),
    }


def to_term(entry: Mapping[str, Any]) -> Term:
    """A term from its JSON form, without the fields left empty."""
    variants = (str(variant).strip() for variant in entry.get("variants", ()))
    return Term(
        source=str(entry["source"]).strip(),
        variants=tuple(variant for variant in variants if variant),
        spellings=_by_language(entry.get("spellings", {})),
        pronunciations=_by_language(entry.get("pronunciations", {})),
    )


def _by_language(texts: Mapping[str, object]) -> dict[str, str]:
    stripped = {language: str(text).strip() for language, text in texts.items()}
    return {language: text for language, text in stripped.items() if text}
