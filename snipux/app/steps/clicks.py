"""The clicks made in other programs while steps are recorded."""

from __future__ import annotations

from PyQt6.QtCore import QElapsedTimer, QObject, QPoint, pyqtSignal

from snipux.app.otherinput import OtherInput

# Two clicks as near as this, as soon as this, are one double click.
_SAME_MS, _SAME_PX = 450, 8


class ClickWatch(QObject):
    clicked = pyqtSignal(QPoint)    # logical, virtual-desktop

    def __init__(self):
        super().__init__()
        self._input = OtherInput()
        self._input.clicked.connect(self._on_clicked)
        self._since = QElapsedTimer()
        self._last: QPoint | None = None

    @property
    def sees(self) -> bool:
        return self._input.sees

    def start(self) -> bool:
        """False where this desktop shows no program the clicks in others."""
        self._last = None
        return self._input.start()

    def stop(self) -> None:
        self._input.stop()

    def _on_clicked(self, at: QPoint) -> None:
        if not self._is_the_last_again(at):
            self.clicked.emit(at)

    def _is_the_last_again(self, at: QPoint) -> bool:
        again = (
            self._last is not None
            and self._since.elapsed() < _SAME_MS
            and (at - self._last).manhattanLength() <= _SAME_PX
        )
        self._last = at
        self._since.start()
        return again
