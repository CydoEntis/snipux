"""The user's own list: words, labels and patterns only they know."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .entries import entry_runs, unspaced_runs
from .scripts import is_hangul, is_unspaced
from .words import RecognizedWord, normalise, pattern_words


@dataclass(frozen=True)
class CustomList:
    """A user's own entries, ready to match with.

    Built once per capture by `custom_list`, never per line: compiling a
    pattern and normalising a phrase are the expensive parts, and a
    screenshot has hundreds of lines.
    """

    words: tuple[tuple[str, ...], ...] = ()
    labels: tuple[tuple[str, ...], ...] = ()
    patterns: tuple[re.Pattern, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.words or self.labels or self.patterns)


def custom_list(entries: dict | None) -> CustomList:
    """Prepare a user's stored list (`setup_desktop.load_hide_list`'s three
    lists) for matching.

    A pattern that cannot compile is dropped here rather than raising: the
    Settings page is what tells the user their line is wrong, and a capture
    must never fail because of a line in a text file.
    """
    entries = entries or {}
    patterns = []
    for source in entries.get("patterns", ()):
        try:
            patterns.append(re.compile(source, re.IGNORECASE))
        except re.error:
            continue
    return CustomList(
        words=tuple(
            tuple(parts) for parts in
            ([normalise(word) for word in entry.split() if normalise(word)]
             for entry in entries.get("words", ()))
            if parts
        ),
        labels=tuple(
            tuple(parts) for parts in
            ([normalise(word) for word in entry.split() if normalise(word)]
             for entry in entries.get("labels", ()))
            if parts
        ),
        patterns=tuple(patterns),
    )


def custom_in_line(words: list[RecognizedWord], taken: set[int], custom: "CustomList"):
    """The user's own words and patterns in this line. Their labels are not
    here -- those join the built-in label table, so they behave exactly like
    `Password` on a form."""
    if not custom:
        return
    texts = [word.text for word in words]
    local = set(taken)

    for pattern in custom.patterns:
        for indexes in pattern_words(texts, pattern):
            if not any(index in local for index in indexes):
                local.update(indexes)
                yield "custom", indexes

    normalised = [normalise(text) for text in texts]
    for entry in custom.words:
        searches = [unspaced_runs] if is_unspaced(entry) else [entry_runs]
        if is_hangul(entry):
            # Both ways round: Korean has spaces, so a misread word can be
            # forgiven, and fixes its particles to the end of a name, which
            # only a look inside the word finds. A misread is not forgiven in
            # two or three characters, where it is another name.
            searches = [unspaced_runs]
            if len("".join(entry)) >= 4:
                searches.append(entry_runs)
        for search in searches:
            for indexes in search(normalised, entry, local):
                local.update(indexes)
                yield "custom", indexes


def is_blank_entry(entry: str) -> bool:
    """Whether a word or label entry holds nothing that could ever match --
    all punctuation, which comparing drops."""
    return not any(normalise(word) for word in entry.split())
