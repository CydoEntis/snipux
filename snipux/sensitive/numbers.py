"""Cards, phone numbers and addresses made of digits."""

from __future__ import annotations

import re

_CARD_TEXT = re.compile(r"^[\d -]+$")

_CARD_GROUPED = re.compile(r"^\d{4}(?:[ -]?\d{4}){2}[ -]?\d{1,7}$")

_PHONE = (
    # North American: (555) 867-5309, 555.867.5309, +1 415 555 0132
    re.compile(r"^(?:\+?\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}$"),
    # Written with a leading + or a trunk 0: +44 20 7946 0958, 0412 345 678
    re.compile(r"^(?:\+|0)\d[\d ().-]{7,16}\d$"),
)

_IP = re.compile(r"^\(?(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\)?[,.;:]?$")

# Characters Windows OCR was measured substituting for digits in screen
# fonts. Kept to those: every extra mapping turns more ordinary words into
# "numbers" (`so` would read as `50`). Applied only when judging whether a
# word is a number, never to the text of anything else.
AS_DIGITS = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "g": "9", "B": "8"})


def number_runs(texts: list[str], taken: set[int]):
    """Cards and phone numbers, which OCR returns as several words.

    Groups consecutive number-like words, then tries the longest stretch of
    each group first so `4539 1488 0343 6467` is one card rather than four
    fragments that match nothing.
    """
    index = 0
    while index < len(texts):
        if index in taken or not is_numberish(texts[index]):
            index += 1
            continue
        end = index
        while end + 1 < len(texts) and end + 1 not in taken and is_numberish(texts[end + 1]):
            end += 1

        start = index
        while start <= end:
            match = None
            for stop in range(end, start - 1, -1):
                kind = _number_kind(texts[start:stop + 1])
                if kind:
                    match = (kind, list(range(start, stop + 1)))
                    break
            if match:
                yield match
                start = match[1][-1] + 1
            else:
                start += 1
        index = end + 1


def _number_kind(run: list[str]) -> str | None:
    joined = " ".join(run).translate(AS_DIGITS)
    digits = re.sub(r"\D", "", joined)
    if _CARD_TEXT.match(joined) and 13 <= len(digits) <= 19:
        if _luhn(digits) or _CARD_GROUPED.match(joined):
            return "card"
    if 10 <= len(digits) <= 15 and any(pattern.match(joined) for pattern in _PHONE):
        return "phone"
    return None


def is_numberish(text: str) -> bool:
    """Mostly digits once OCR's usual substitutions are undone, and made
    only of what a card or phone number is written with.

    At least one real digit is required: a substitution can repair a
    misread number, but a word with no digit at all is a word.
    """
    if not any(char.isdigit() for char in text):
        return False
    mapped = text.translate(AS_DIGITS)
    if not re.fullmatch(r"[\d()+ .-]+", mapped):
        return False
    alphanumeric = [char for char in text if char.isalnum()]
    return bool(alphanumeric) and sum(c.isdigit() for c in mapped) / len(alphanumeric) >= 0.7


def is_ip(text: str) -> bool:
    match = _IP.match(text.translate(AS_DIGITS))
    return bool(match) and all(int(octet) <= 255 for octet in match.groups())


def _luhn(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0
