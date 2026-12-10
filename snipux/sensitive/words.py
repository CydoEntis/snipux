"""Recognised words, and what a detector is told about them."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from PySide6.QtCore import QRectF


class RecognitionFailed(Exception):
    """Text recognition could not read the picture at all: it timed out,
    could not start, or the OS has no recognition language installed.

    An exception and not an empty result, because an empty result already
    has a meaning -- "read it, and there are no words" -- and the two must
    never be confused: after the first, nothing was checked and nothing was
    hidden. The message is the reason, written to finish the sentence
    "Sensitive text was not hidden: ...".
    """


@dataclass(frozen=True)
class RecognizedWord:
    """One word OCR returned. `image_rect` is in recognised-image pixels."""

    text: str
    image_rect: QRectF


@dataclass(frozen=True)
class Finding:
    """A value to hide. `image_rect` is in recognised-image pixels and
    covers every word the value spans."""

    kind: str
    image_rect: QRectF


PUNCTUATION = ".,;:()[]{}\"'"


def normalise(text: str) -> str:
    """`text` as entries and labels are compared: case folded, and only
    letters, digits, `'` and `-` kept -- letters of any script, so a name in
    Cyrillic or Greek is compared as itself rather than as nothing. NFKC
    first, because OCR and a keyboard spell one character differently
    (composed or not, full width or not). Combining marks stay: Devanagari
    and Thai write vowels with them.
    """
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return "".join(
        char for char in folded
        if char.isalnum() or char in "'-" or unicodedata.category(char).startswith("M")
    )


def pattern_words(texts: list[str], pattern: re.Pattern):
    """Word indexes covered by each match of `pattern` over the line's text,
    rebuilt with single spaces. A word only partly inside a match is
    covered whole -- OCR gives no character positions to cut it at."""
    offsets, position = [], 0
    for text in texts:
        offsets.append((position, position + len(text)))
        position += len(text) + 1
    joined = " ".join(texts)
    for match in pattern.finditer(joined):
        indexes = [i for i, (start, end) in enumerate(offsets) if start < match.end() and end > match.start()]
        if indexes:
            yield indexes


def char_width(word: RecognizedWord) -> float:
    return word.image_rect.width() / max(1, len(word.text))


def line_rect(line: list[RecognizedWord]) -> QRectF:
    rect = QRectF(line[0].image_rect)
    for word in line[1:]:
        rect = rect.united(word.image_rect)
    return rect


def line_height(line: list[RecognizedWord]) -> float:
    return max(word.image_rect.height() for word in line)


def free_indexes(lines, line_index, taken) -> list[int]:
    return [i for i in range(len(lines[line_index])) if (line_index, i) not in taken]
