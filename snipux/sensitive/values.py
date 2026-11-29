"""Whether a word could be a credential, or more of one."""

from __future__ import annotations

import re

from .numbers import is_numberish
from .words import PUNCTUATION


def looks_like_credential(text: str) -> bool:
    """Could this word, sitting after a bare label, be a password? It has
    a digit, a symbol, or a capital after a lowercase letter -- which
    `Reset` and `below` do not. Short is fine: PINs are four digits."""
    bare = text.strip(PUNCTUATION + "?!")
    if len(bare) < 3:
        return False
    return (
        any(char.isdigit() for char in bare)
        or any(char in "!#$%^&*_-+=~@" for char in bare)
        or bool(re.search(r"[a-z][A-Z]", bare))
    )


def looks_like_value(text: str) -> bool:
    """A text label's value, with no `:` to say so, has to start with
    something no sentence starts with: a digit, an `@`, or a credential."""
    return any(char.isdigit() for char in text) or "@" in text or looks_like_credential(text)


def with_continuations(texts: list[str], indexes: list[int], taken: set[int]) -> list[int]:
    """`indexes` plus whatever words straight after it are more of the same
    value. OCR splits long keys where the font leaves a slightly wider gap
    between two glyphs, so a value keeps the code-like words that follow."""
    run = list(indexes)
    follower = run[-1] + 1
    while follower < len(texts) and follower not in taken and _continues_key(texts[follower]):
        run.append(follower)
        follower += 1
    return run


def _continues_key(text: str) -> bool:
    """Whether a word after a key is more of that key rather than the next
    thing on the line. Code-like, and not a value of its own: an address,
    a number or anything with a dot or `@` in it starts something new."""
    if any(char in text for char in ".@") or is_numberish(text):
        return False
    return _looks_like_code(text)


def _looks_like_code(text: str) -> bool:
    """A fragment of a split key: has a digit, an underscore or dash, or a
    capital after a lowercase letter. Plain words -- including a capitalised
    one like `Deploy` -- are not."""
    bare = text.strip(PUNCTUATION)
    if len(bare) < 4:
        return False
    return (
        any(char.isdigit() for char in bare)
        or "_" in bare or "-" in bare
        or bool(re.search(r"[a-z][A-Z]", bare))
    )
