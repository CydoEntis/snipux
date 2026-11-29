"""Scripts whose words are not set apart by spaces."""

from __future__ import annotations

from .words import normalise

# Scripts written without spaces between words: Thai to Myanmar, Khmer, kana,
# and the Han blocks.
_UNSPACED = (
    (0x0E00, 0x0EFF), (0x1000, 0x109F), (0x1780, 0x17FF), (0x3040, 0x30FF),
    (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0x20000, 0x3FFFF),
)

_HANGUL = (0xAC00, 0xD7AF)


def is_hangul(entry: tuple[str, ...]) -> bool:
    return any(_HANGUL[0] <= ord(char) <= _HANGUL[1] for part in entry for char in part)


def is_unspaced(entry: tuple[str, ...]) -> bool:
    return any(
        low <= ord(char) <= high for part in entry for char in part for low, high in _UNSPACED
    )


# Where one character is a syllable or a word: kana, Han and Hangul.
_DENSE = (
    (0x3040, 0x30FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), _HANGUL,
    (0xF900, 0xFAFF), (0x20000, 0x3FFFF),
)


def is_dense_entry(entry: str) -> bool:
    """Whether an entry is in a script where two characters make a name."""
    return all(
        any(low <= ord(char) <= high for low, high in _DENSE)
        for word in entry.split()
        for char in normalise(word)
    )
