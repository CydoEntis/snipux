"""How much of a replay the chooser offers, and how a length reads."""

from __future__ import annotations

from snipux.i18n import tr

_OFFERED = (60, 180, 300, 600, 900, 1800)
# A choice within this much of all there is would save the same thing twice.
_CLOSE_SECONDS = 10


def clock(seconds: float) -> str:
    """"1:05", "12:00", "1:00:00"."""
    whole = max(0, round(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def length_choices(buffered: float) -> list[tuple[int, str]]:
    """(seconds, label), shortest first: each of the usual lengths there is
    more than enough of, then All, which is the default. `buffered` is how
    much the buffer holds now."""
    offered = [
        (seconds, tr("{n} min", n=seconds // 60))
        for seconds in _OFFERED
        if seconds + _CLOSE_SECONDS < buffered
    ]
    everything = max(1, round(buffered))
    return [*offered, (everything, tr("All ({length})", length=clock(buffered)))]


def keep_label(seconds: int) -> str:
    """How long a buffer keeps, as Settings and the tray say it."""
    if seconds < 60:
        return tr("{n} s", n=seconds)
    return tr("{n} min", n=seconds // 60)
