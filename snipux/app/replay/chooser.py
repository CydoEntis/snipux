"""Asking how much of a replay to save, and of what, on a bar by the
pointer. Enter takes what is chosen to begin with: all of it, the whole
screen."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor, QGuiApplication

from snipux import platform
from snipux.app.replay.lengths import length_choices
from snipux.webui import paint_with_entis

# Between the pointer and the bar.
_GAP = 16


@dataclass(frozen=True)
class Choice:
    seconds: int
    focused_window: bool = False


class ReplayChooser:
    def __init__(self):
        self.bar = None
        self._choice: Choice | None = None
        self._then: Callable[[Choice | None], None] | None = None

    @property
    def is_open(self) -> bool:
        return self.bar is not None

    def ask(
        self, buffered: float, window_why_not: str, then: Callable[[Choice | None], None]
    ) -> None:
        """`then` is told the choice, or None for Cancel; `window_why_not` is
        "" where the focused window is known."""
        from snipux.flowbars import ReplayBar

        lengths = length_choices(buffered)
        self._choice = Choice(lengths[-1][0])
        self._then = then
        self.bar = ReplayBar(lengths, window_why_not)
        paint_with_entis(self.bar, looks_the_same=True)
        self.bar.lengthChosen.connect(self._length)
        self.bar.windowChosen.connect(self._window)
        self.bar.saveClicked.connect(lambda: self._end(self._choice))
        self.bar.cancelClicked.connect(lambda: self._end(None))
        self._show()

    def _show(self) -> None:
        self.bar.show_length(self._choice.seconds)
        self.bar.show_window(False)
        spot = _near_pointer(self.bar.sizeHint().width(), self.bar.height())
        self.bar.move(spot.topLeft())
        platform.current.place_recording_controls(self.bar, spot.topLeft(), spot.size())
        self.bar.show()
        self.bar.raise_()
        self.bar.activateWindow()
        self.bar.setFocus()
        platform.current.exclude_from_capture(self.bar)

    def _length(self, seconds: int) -> None:
        self._choice = Choice(seconds, self._choice.focused_window)
        self.bar.show_length(seconds)

    def _window(self, focused: bool) -> None:
        self._choice = Choice(self._choice.seconds, focused)
        self.bar.show_window(focused)

    def _end(self, choice: Choice | None) -> None:
        bar, then = self.bar, self._then
        self.bar = self._then = None
        if bar is not None:
            bar.close()
            bar.deleteLater()
        if then is not None:
            then(choice)

    def close(self) -> None:
        self._end(None)


def _near_pointer(width: int, height: int) -> QRect:
    """Above the pointer, inside its monitor (logical virtual desktop)."""
    pointer = QCursor.pos()
    screen = QGuiApplication.screenAt(pointer) or QGuiApplication.primaryScreen()
    area = screen.availableGeometry() if screen is not None else QRect(0, 0, width, height)
    left = min(max(pointer.x() - width // 2, area.left()), area.right() - width)
    top = pointer.y() - height - _GAP
    if top < area.top():
        top = pointer.y() + _GAP
    return QRect(QPoint(left, top), QRect(0, 0, width, height).size())
