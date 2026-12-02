"""What is clicked and pressed in other programs, while something needs it."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QPoint, QTimer, pyqtSignal
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QApplication

from snipux import platform
from snipux.platform.base.inputwatch import Clicked, InputWatch, Pressed

_POLL_MS = 15


class OtherInput(QObject):
    clicked = pyqtSignal(QPoint)    # logical, virtual-desktop
    pressed = pyqtSignal(str)       # "Ctrl+Shift+S"

    def __init__(self):
        super().__init__()
        self._watch: InputWatch | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._poll)

    @property
    def sees(self) -> bool:
        return self._watch is not None

    def start(self) -> bool:
        """False where this desktop shows no program what is done in others."""
        self.stop()
        self._watch = platform.current.watch_input()
        if self.sees:
            self._timer.start()
        return self.sees

    def stop(self) -> None:
        self._timer.stop()
        if self._watch is not None:
            self._watch.close()
            self._watch = None

    def _poll(self) -> None:
        for each in self._watch.poll():
            if self._watch is None:
                return          # whoever was told has had enough
            self._tell(each)

    def _tell(self, each: Clicked | Pressed) -> None:
        if isinstance(each, Pressed):
            self.pressed.emit(each.keys)
            return
        at = QCursor.pos()
        # Snipux's own windows are not what is being recorded.
        if QApplication.topLevelAt(at) is None:
            self.clicked.emit(at)
