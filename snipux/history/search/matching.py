"""Which of the recents has what is looked for."""

from __future__ import annotations

from typing import Callable

from ..catalog import Catalog
from ..describing import kind_of, type_words
from ..entries import Entry, file_of, text_of


def matching(
    entries: list[Entry], wanted: str, words_of: Callable[[Entry], str], catalog: Catalog
) -> list[Entry]:
    """Those with every word of `wanted` in them somewhere, in any order: in
    the window they were taken of, their type, their name or what they say."""
    terms = wanted.casefold().split()
    if not terms:
        return entries
    return [
        entry for entry in entries
        if all(term in _said_by(entry, words_of, catalog) for term in terms)
    ]


def _said_by(entry: Entry, words_of: Callable[[Entry], str], catalog: Catalog) -> str:
    path = file_of(entry)
    return " ".join((
        catalog.window_of(entry),
        type_words(kind_of(entry)),
        text_of(entry) or "",
        path.name if path is not None else "",
        words_of(entry),
    )).casefold()
