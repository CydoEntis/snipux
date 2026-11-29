"""Bank account numbers."""

from __future__ import annotations

import re

_IBAN_START = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]*$")

_IBAN_GROUP = re.compile(r"^[A-Z0-9]{1,4}$")


def ibans(texts: list[str], taken: set[int]):
    """IBANs, written whole or in groups of four, confirmed by their own
    mod-97 check digits -- which is what lets an IBAN be found by shape
    alone without flagging every capitalised code on screen."""
    index = 0
    while index < len(texts):
        if index in taken or not _IBAN_START.match(texts[index]):
            index += 1
            continue
        found = None
        last = index
        while last + 1 < len(texts) and last + 1 not in taken and last - index < 9 and _IBAN_GROUP.match(texts[last + 1]):
            last += 1
        for stop in range(last, index - 1, -1):
            compact = "".join(texts[index:stop + 1])
            if 15 <= len(compact) <= 34 and _iban_checks(compact):
                found = list(range(index, stop + 1))
                break
        if found:
            yield found
            index = found[-1] + 1
        else:
            index += 1


def _iban_checks(compact: str) -> bool:
    rearranged = compact[4:] + compact[:4]
    digits = "".join(str(int(char, 36)) for char in rearranged)
    return int(digits) % 97 == 1
