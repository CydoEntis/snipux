"""Values a `:` or `=` ties to a name, and a bare name's."""

from __future__ import annotations

from .labels import label_at
from .names import NAME_AND_VALUE, name_strength
from .values import looks_like_credential, with_continuations
from .words import RecognizedWord, char_width, normalise

# A tied value ends at a gap wider than this many of the previous word's
# own characters. Measured on Windows OCR: a dropped underscore inside a
# token and a real space both leave 0.5-1.4 characters, so no gap can tell
# them apart -- only a column-sized gap reliably ends a value.
_TIED_VALUE_MAX_GAP = 2.5

# Adjacent words glued back together when a bare label's value was split.
_SPLIT_VALUE_MAX_GAP = 1.5

_SPLIT_VALUE_MAX_WORDS = 3


def tied_values_in_line(words: list[RecognizedWord], taken: set[int], labels=None):
    """Values a `:` or `=` ties to a credential name -- `API_KEY=...`,
    `password: ...`, `DB_PASS = ...` -- taken whole, before any shape rule
    can claim a fragment of one.

    Whole means to the end of the line. OCR drops underscores and splits
    tokens there (`KEY=api-123445534534` + `asdasdasdasdas`), and the gap it
    leaves is the width of a space, so a split token and a value followed
    by words look identical. Config and `.env` lines end with the value,
    and where prose does follow one, covering it costs a click; leaving the
    tail of a key showing costs the key. A value still ends at a
    column-sized gap or at the next `NAME=` pair.
    """
    texts = [word.text for word in words]
    normalised = [normalise(text) for text in texts]
    local = set(taken)
    for index in range(len(texts)):
        if index in local:
            continue
        text = texts[index].strip("\"'`,;()[]{}")
        match = NAME_AND_VALUE.match(text)
        if match and name_strength(match["label"]):
            start = index if match["value"].strip("\"'` ") else index + 1
        elif name_strength(text.strip("?!")) and index + 1 < len(texts) and texts[index + 1].strip() in (":", "="):
            start = index + 2
        else:
            continue
        if start >= len(texts) or start in local:
            continue
        indexes = rest_of_value(words, [start], local, normalised, labels)
        local.update(indexes)
        yield "labelled", indexes


def rest_of_value(words: list[RecognizedWord], indexes: list[int], taken: set[int], normalised: list[str], labels=None) -> list[int]:
    run = list(indexes)
    while True:
        last, following = run[-1], run[-1] + 1
        if following >= len(words) or following in taken:
            break
        gap = words[following].image_rect.left() - words[last].image_rect.right()
        if gap > _TIED_VALUE_MAX_GAP * char_width(words[last]):
            break
        if _starts_new_pair(words[following].text) or label_at(normalised, following, labels):
            break
        run.append(following)
    return run


def shortest_credential_run(words: list[RecognizedWord], start: int, taken: set[int]) -> list[int] | None:
    """The fewest adjacent words from `start` that, glued together, look
    like a credential -- `Testl` + `23123` is how OCR read `Test123123` --
    plus whatever code-like words continue it. None when nothing within
    reach does, so a sentence after a label is left alone."""
    texts = [word.text for word in words]
    run: list[int] = []
    for index in range(start, min(start + _SPLIT_VALUE_MAX_WORDS, len(words))):
        if index in taken:
            break
        if run:
            gap = words[index].image_rect.left() - words[run[-1]].image_rect.right()
            if gap > _SPLIT_VALUE_MAX_GAP * char_width(words[run[-1]]):
                break
        run.append(index)
        if looks_like_credential("".join(texts[i] for i in run)):
            return with_continuations(texts, run, taken)
    return None


def _starts_new_pair(text: str) -> bool:
    match = NAME_AND_VALUE.match(text.strip("\"'`,;()[]{}"))
    return bool(match) and len(match["label"]) >= 2
