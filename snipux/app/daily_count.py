"""When the once-a-day count (`snipux.usage`) is sent."""

from __future__ import annotations

import datetime
from typing import Callable

from PySide6.QtCore import QTimer

from snipux import setup_desktop, usage

# Snipux stays resident for days, so becoming resident is not enough: a
# computer left running all week must still count each day it is used.
_RECHECK_MS = 60 * 60 * 1000


class DailyCount:
    """Sends the count when today has none yet, and stamps the day only
    once snipux.com has answered -- a day with no network is tried again
    an hour later rather than used up."""

    def __init__(self, opener: Callable[[str], int] | None = None):
        # `opener` is passed only by tests, which must never reach the network.
        self._opener = opener
        # Held, like the update check's, so it is not collected mid-emit.
        self._ping: usage.UsagePing | None = None
        self._timer = QTimer()
        self._timer.setInterval(_RECHECK_MS)
        self._timer.timeout.connect(self.check)

    def start(self) -> None:
        """Count now if today has no count, then look again every hour."""
        self.check()
        self._timer.start()

    def check(self) -> bool:
        """Send the count if it is due. Whether one went out."""
        if self._ping is not None or not setup_desktop.load_count_usage():
            return False
        today = datetime.date.today().isoformat()
        if setup_desktop.load_usage_counted_on() == today:
            return False
        url = usage.this_ping_url(setup_desktop.load_update_channel())
        ping = usage.UsagePing(url, self._opener)
        ping.finished.connect(lambda counted: self._on_answered(counted, today))
        self._ping = ping
        ping.start()
        return True

    def _on_answered(self, counted: bool, day: str) -> None:
        self._ping = None
        if counted:
            setup_desktop.save_usage_counted_on(day)
