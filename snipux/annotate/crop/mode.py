"""Cropping as something the window is doing, or is not."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from .bar import CropBar
from .crop import Crop


class CropMode(QObject):
    # Nothing else the window does can go on alongside it.
    starting = Signal()
    # Started, or over.
    switched = Signal()
    # What is kept is not what was.
    changed = Signal()

    def __init__(self, crop: Crop, bar: CropBar, parent: QObject | None = None):
        super().__init__(parent)
        self._crop = crop
        self._bar = bar
        crop.dragged.connect(self._say_size)
        bar.done_button.clicked.connect(self.apply)
        bar.whole_button.clicked.connect(crop.reset)
        bar.cancel_button.clicked.connect(self.cancel)
        bar.aspectPicked.connect(crop.set_aspect)
        bar.whole_button.clicked.connect(self._free_shape)

    def begin(self) -> None:
        if self._crop.is_active() or self._crop.size.isEmpty():
            return
        self.starting.emit()
        self._crop.aspect = None
        self._free_shape()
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

    def _free_shape(self) -> None:
        self._bar.show_aspect(None)

    def _say_size(self) -> None:
        self._bar.show_size(self._crop.pending.size(), self._crop.size)
