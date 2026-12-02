"""How long a recording has run."""

from __future__ import annotations

import time


class RecordingClock:
    """Recorded length rather than wall clock, across as many pauses as the
    user makes."""

    def __init__(self):
        self.reset()

    def start(self) -> None:
        self.reset()
        self._started_at = time.monotonic()

    def reset(self) -> None:
        self._started_at: float | None = None
        self._paused_at: float | None = None
        self._paused_total = 0.0

    @property
    def is_paused(self) -> bool:
        return self._paused_at is not None

    def pause(self) -> None:
        self._paused_at = time.monotonic()

    def resume(self) -> None:
        self._paused_total += time.monotonic() - self._paused_at
        self._paused_at = None

    @property
    def elapsed(self) -> float:
        """In seconds, and none of them paused."""
        if self._started_at is None:
            return 0.0
        now = time.monotonic()
        paused = self._paused_total
        if self._paused_at is not None:
            paused += now - self._paused_at
        return now - self._started_at - paused

    def elapsed_text(self) -> str:
        """The recorded time as the clock shows it, or "0:00" if nothing is
        running. One formatting rule, so the summary cannot disagree with
        the clock the user was just watching.

        Wall clock minus every paused span, the one still running included,
        so pausing needs no separate "freeze the timer" mechanism: each
        second a pause continues, both terms grow by the same second and the
        reading does not move.
        """
        return "0:00" if self._started_at is None else _clock_text(self.elapsed)

    def pause_text(self) -> str:
        """How long the *current* pause has run, for the Resume control's
        own growing "Resume · 0:12" -- distinct from `elapsed_text()`,
        which is frozen for exactly as long as this one is counting up.
        """
        if self._paused_at is None:
            return "0:00"
        return _clock_text(time.monotonic() - self._paused_at)


def _clock_text(seconds: float) -> str:
    # Zero-padded, as the spec's clock is: a mono clock that gains a
    # digit at 10:00 shifts everything right of it, and the whole
    # argument for putting the clock left of Stop was that it does not.
    minutes, left = divmod(max(0, int(seconds)), 60)
    return f"{minutes:02d}:{left:02d}"
