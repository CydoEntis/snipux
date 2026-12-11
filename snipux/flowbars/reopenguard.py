"""Keeping a menu shut on the press that shut it."""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QWidget


class MenuReopenGuard:
    """Why a menu does not reopen when the chip that opened it is clicked
    again.

    A popup takes the mouse for as long as it is up, so the press that
    dismisses it never reaches the chip underneath -- until the popup has
    closed, at which point that same press arrives at the chip, which opens
    the menu it just closed. What the user sees is a menu that cannot be
    shut by clicking the control that opened it: it flickers and comes
    straight back. `WA_NoMouseReplay` is Qt's answer and does not cover
    this, because the chip is a widget in another top-level window rather
    than under the popup's own replay.

    Elapsed time alone cannot tell that press apart from a deliberate
    second click, so this also asks *where the pointer is*: only the chip
    the pointer is actually over is blocked, which is what lets clicking a
    different chip close one menu and open the other in a single press --
    the behaviour the bars are supposed to have.

    One guard per opener. Shared by the chooser row and every bar menu,
    which all have the same chip-opens-a-popup shape.
    """

    # Long enough to cover the popup closing and the press being delivered,
    # short enough that a person clicking the same chip twice on purpose is
    # never refused: a deliberate reopen is hundreds of milliseconds away.
    WINDOW_MS = 250

    def __init__(self) -> None:
        self._closed_at: float | None = None

    def note_closed(self) -> None:
        """Called when the menu closes, however it closed."""
        self._closed_at = time.monotonic()

    def blocks_reopen(self, opener: QWidget) -> bool:
        """Whether an open request from `opener` is that dismissing press
        arriving late, rather than a new click."""
        if self._closed_at is None:
            return False
        if (time.monotonic() - self._closed_at) * 1000 > self.WINDOW_MS:
            return False
        origin = opener.mapToGlobal(QPoint(0, 0))
        return QRect(origin, opener.size()).contains(QCursor.pos())
