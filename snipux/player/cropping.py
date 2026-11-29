"""Cropping as something the window is doing, or is not."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal

from .canvas.crop import Crop
from .footer import PlayerFooter
from .timeline import TimelinePanel


class CropMode(QObject):
    # Nothing else the window does can go on alongside it.
    starting = pyqtSignal()
    # Started, or over.
    switched = pyqtSignal()
    # What is kept is not what was.
    changed = pyqtSignal()

    def __init__(
        self,
        crop: Crop,
        panel: TimelinePanel,
        footer: PlayerFooter,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._crop = crop
        self._footer = footer
        footer.crop_button.clicked.connect(self.toggle)
        panel.crop_done_button.clicked.connect(self.apply)
        panel.crop_whole_button.clicked.connect(crop.reset)
        panel.crop_cancel_button.clicked.connect(self.cancel)

    def toggle(self) -> None:
        if self._crop.is_active():
            self.apply()
            return
        if self._crop.size.isEmpty():
            return
        self.starting.emit()
        self._crop.begin()
        self._say("Done cropping")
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
        self._say("Crop")
        if self._crop.kept != before:
            self.changed.emit()
        self.switched.emit()

    def _say(self, text: str) -> None:
        self._footer.crop_button.setText(text)
        self._footer.status.fit()
