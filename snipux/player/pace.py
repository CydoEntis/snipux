"""How long what is being written will still take."""

from __future__ import annotations

import time

from ..i18n import ntr

# Before this much of it, a guess is off by several times.
_WORTH_GUESSING_S = 1.5
_WORTH_GUESSING = 0.03


class Pace:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._started = self._said_at = clock()
        self._percent = -1

    def is_news(self, percent: int) -> bool:
        """Whether there is another percent to say, or another second."""
        return percent != self._percent or self._clock() - self._said_at >= 1

    def left(self, fraction: float) -> str:
        """In words, or nothing while it is too early to tell."""
        self._said_at = now = self._clock()
        self._percent = int(fraction * 100)
        taken = now - self._started
        if taken < _WORTH_GUESSING_S or fraction < _WORTH_GUESSING:
            return ""
        return in_words(taken / fraction * (1 - fraction))


def in_words(seconds: float) -> str:
    if seconds >= 90:
        minutes = round(seconds / 60)
        return ntr("About {n} minute left", "About {n} minutes left", minutes)
    # In fives above ten: a guess that changes every time is not read.
    whole = max(1, round(seconds) if seconds < 10 else round(seconds / 5) * 5)
    return ntr("About {n} second left", "About {n} seconds left", whole)
