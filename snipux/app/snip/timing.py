"""How long a snip took to open."""

from __future__ import annotations

from snipux import log

# Above this, the wait between the shortcut and the frozen screen is
# long enough to be felt. A desk of three 1440p monitors measures about
# 80 ms, and about 200 ms for the first snip after launch.
_SLOW_SNIP_MS = 300


class SnipTiming:
    """"Snipping feels slow" used to be unanswerable: nothing recorded
    whether the time went on reading the screen or on building and showing
    the overlay, and the two have different causes."""

    def __init__(self):
        self.last_ms: dict[str, float] = {}

    def note(self, requested: float, captured: float, shown: float) -> None:
        """Every snip is timed; only a slow one reaches snipux.log, so the
        file a problem report attaches says which half it was."""
        capture_ms = (captured - requested) * 1000
        overlay_ms = (shown - captured) * 1000
        self.last_ms = {"capture": capture_ms, "overlay": overlay_ms}
        if capture_ms + overlay_ms >= _SLOW_SNIP_MS:
            log.note(
                f"Note: slow snip: {capture_ms + overlay_ms:.0f} ms to open "
                f"(reading the screen {capture_ms:.0f} ms, "
                f"showing the overlay {overlay_ms:.0f} ms)"
            )
