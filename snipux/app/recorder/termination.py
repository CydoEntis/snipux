"""Saving a recording when the session ends under it."""

from __future__ import annotations

import signal
from typing import Callable

from PySide6.QtCore import QTimer


class TerminationWatch:
    """Quits properly when the process is asked to go, which is how a Linux
    logout ends a session.

    Only while recording, and never over a handler somebody else set: Python
    runs one between its own instructions, and an idle snipux executes none
    for minutes -- it would have stopped being possible to `kill` it at all.
    A recording ticks every second.
    """

    def __init__(self, quit: Callable[[], None]):
        self._quit = quit
        self._watching = False

    def start(self) -> None:
        try:
            if signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
                # Not from in here, which may be inside any Qt call.
                signal.signal(
                    signal.SIGTERM, lambda *_: QTimer.singleShot(0, self._quit)
                )
                self._watching = True
        except ValueError:
            # Not the main thread.
            pass

    def stop(self) -> None:
        if self._watching:
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            self._watching = False
