"""Cropping as something the window is doing, or is not."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from .bar import CropBar
from .crop import Crop


class CropMode(QObject):
    # Nothing else the window does can go on alongside it.
    starting = pyqtSignal()
    # Started, or over.
    switched = pyqtSignal()
    # What is kept is not what was.
    changed = pyqtSignal()

    def __init__(self, crop: Crop, bar: CropBar, parent: QObject | None = None):
        super().__init__(parent)
        self._crop = crop
        self._bar = bar
        crop.dragged.connect(self._say_size)
        bar.done_button.clicked.connect(self.apply)
        bar.whole_button.clicked.connect(crop.reset)
        bar.cancel_button.clicked.connect(self.cancel)

    def begin(self) -> None:
        if self._crop.is_active() or self._crop.size.isEmpty():
            return
        self.starting.emit()
        self._crop.begin()
        self._say_size()
        self.switched.emit()

    def apply(self) -> None:
        self._end(apply=True)

    def cancel(self) -> None:
        self._end(apply=False)

    def _end(self, *, apply: bool) -> None:
        if not self._crop.is_active():
            return
        before = self._crop.kept
        self._crop.end(apply)
        if self._crop.kept != before:
            self.changed.emit()
        self.switched.emit()

    def _say_size(self) -> None:
        self._bar.show_size(self._crop.pending.size(), self._crop.size)
