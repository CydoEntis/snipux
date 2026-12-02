"""Whether the picture is on a backdrop, and which."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject, QRect, pyqtSignal

from ... import setup_desktop
from ...backdrop import Backdrop
from .panel import BackdropPanel

if TYPE_CHECKING:
    from ..canvas import ImageCanvas

# Between the panel and the bottom of the canvas.
_GAP = 14


class Backing(QObject):
    # What the picture is on is not what it was.
    changed = pyqtSignal()
    # There is more or less of the canvas for the picture.
    panelMoved = pyqtSignal()

    def __init__(self, canvas: ImageCanvas, parent: QObject):
        super().__init__(parent)
        self._canvas = canvas
        self._last = setup_desktop.load_backdrop()
        self.panel = BackdropPanel(self._last, canvas)
        self.panel.hide()
        self.panel.changed.connect(self._put_on)
        self.panel.removed.connect(self.remove)

    def is_open(self) -> bool:
        # Hidden, not visible: a window not yet on screen has no visible
        # children.
        return not self.panel.isHidden()

    def toggle(self) -> None:
        """One click puts the picture on the backdrop last used."""
        if self._canvas.backdrop is None:
            self._put_on(self._last)
            self._show(True)
        else:
            self._show(not self.is_open())

    def close(self) -> bool:
        was_open = self.is_open()
        self._show(False)
        return was_open

    def forget(self) -> None:
        """For another picture, which is not on one."""
        self._canvas.set_backdrop(None)
        self.close()

    def remove(self) -> None:
        self.forget()
        self.changed.emit()

    def remember(self) -> None:
        """The next picture starts with what was good enough to keep."""
        backdrop = self._canvas.backdrop
        if backdrop is not None and backdrop != setup_desktop.load_backdrop():
            setup_desktop.save_backdrop(backdrop)

    def _put_on(self, backdrop: Backdrop) -> None:
        self._last = backdrop
        self._canvas.set_backdrop(backdrop)
        self.changed.emit()

    def _show(self, shown: bool) -> None:
        if shown != self.is_open():
            self.panel.setVisible(shown)
            self.panelMoved.emit()

    # -- where it is -----------------------------------------------------

    def place(self) -> None:
        size = self.panel.sizeHint()
        self.panel.setGeometry(QRect(
            round((self._canvas.width() - size.width()) / 2),
            self._canvas.height() - _GAP - size.height(),
            size.width(), size.height(),
        ))
        self.panel.raise_()

    @property
    def top(self) -> int:
        """Where it begins, or the bottom of the canvas while it is away."""
        room = self.panel.sizeHint().height() + _GAP if self.is_open() else 0
        return self._canvas.height() - room
