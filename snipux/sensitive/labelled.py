"""Values recognised by a label on the same line."""

from __future__ import annotations

from .labels import label_at
from .names import NAME_AND_VALUE, name_strength
from .tied import rest_of_value, shortest_credential_run
from .values import looks_like_value
from .words import RecognizedWord, normalise

_SAME_VALUE_GAP = 3.0       # a wider gap inside a line ends a text value


def labels_in_line(words: list[RecognizedWord], taken: set[int], labels=None):
    texts = [word.text for word in words]
    local = set(taken)

    for index in range(len(texts)):
        indexes = _named_value(words, index, local)
        if indexes:
            local.update(indexes)
            yield "labelled", indexes

    normalised = [normalise(text) for text in texts]
    height = max(word.image_rect.height() for word in words)
    index = 0
    while index < len(texts):
        match = label_at(normalised, index, labels)
        if not match or index in local:
            index += 1
            continue
        length, category = match
        last = index + length - 1
        explicit = texts[last].rstrip().endswith((":", "="))
        value = last + 1
        if value < len(texts) and texts[value].strip() in (":", "=", "-", "–"):
            explicit, value = True, value + 1
        if value >= len(texts) or value in local:
            index = last + 1
            continue
        if category == "token":
            indexes = (
                rest_of_value(words, [value], local, normalised, labels) if explicit
                else shortest_credential_run(words, value, local)
            )
            if indexes:
                local.update(indexes)
                yield "labelled", indexes
        elif explicit or looks_like_value(texts[value]):
            end = value
            while (
                end + 1 < len(texts)
                and end + 1 not in local
                and not label_at(normalised, end + 1, labels)
                and words[end + 1].image_rect.left() - words[end].image_rect.right() <= _SAME_VALUE_GAP * height
            ):
                end += 1
            indexes = list(range(value, end + 1))
            local.update(indexes)
            yield "labelled", indexes
        index = last + 1


def _named_value(words: list[RecognizedWord], index: int, taken: set[int]) -> list[int] | None:
    """The value after a bare credential name with no `:` or `=` --
    `password Test123123`, `PIN 4821` -- when what follows looks like a
    credential. Tied names are `tied_values_in_line`'s.
    """
    if index in taken:
        return None
    text = words[index].text.strip("\"'`,;()[]{}")
    if NAME_AND_VALUE.match(text) or name_strength(text.strip("?!")) != "strong":
        return None
    following = index + 1
    if following >= len(words) or following in taken or words[following].text.strip() in (":", "="):
        return None
    return shortest_credential_run(words, following, taken)
