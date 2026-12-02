"""Which of the recents has what is looked for."""

from __future__ import annotations

from typing import Callable

from ..entries import Entry, file_of, text_of


def matching(
    entries: list[Entry], wanted: str, words_of: Callable[[Entry], str]
) -> list[Entry]:
    """Those with every word of `wanted` in them somewhere, in any order."""
    terms = wanted.casefold().split()
    if not terms:
        return entries
    return [
        entry for entry in entries
        if all(term in _said_by(entry, words_of) for term in terms)
    ]


def _said_by(entry: Entry, words_of: Callable[[Entry], str]) -> str:
    path = file_of(entry)
    return " ".join(
        (text_of(entry) or "", path.name if path is not None else "", words_of(entry))
    ).casefold()
