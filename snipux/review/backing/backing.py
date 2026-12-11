"""Whether the picture is on a backdrop, and which."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPoint, Signal
from PySide6.QtWidgets import QWidget

from ... import setup_desktop
from ...backdrop import Backdrop
from .panel import BackdropPanel

if TYPE_CHECKING:
    from ..canvas import ImageCanvas

# Between the pop-up and the bottom of the canvas, and from its right edge.
_FOOT = 4
_EDGE = 12


class Backing(QObject):
    # What the picture is on is not what it was.
    changed = Signal()
    # The pop-up has opened or closed.
    panelMoved = Signal()

    def __init__(self, canvas: ImageCanvas, parent: QObject):
        super().__init__(parent)
        self._canvas = canvas
        self.last = setup_desktop.load_backdrop()
        self.panel = BackdropPanel(self.last, setup_desktop.load_backdrop_always(), canvas)
        self.panel.hide()
        self.panel.changed.connect(self._put_on)
        self.panel.switched.connect(self._set_on)
        self.panel.alwaysChanged.connect(self._on_always)
        # The footer button the pop-up opens over.
        self.anchor: QWidget | None = None

    @property
    def is_on(self) -> bool:
        return self._canvas.backdrop is not None

    def is_open(self) -> bool:
        # Hidden, not visible: a window not yet on screen has no visible
        # children.
        return not self.panel.isHidden()

    def toggle(self) -> None:
        """One click puts the picture on the backdrop last used, or takes it
        off."""
        self._set_on(not self.is_on)

    def toggle_panel(self) -> None:
        if not self.is_open():
            # Another window may have changed these since.
            self.panel.always.setChecked(setup_desktop.load_backdrop_always())
            self._sync()
        self._show(not self.is_open())

    def close(self) -> bool:
        was_open = self.is_open()
        self._show(False)
        return was_open

    def start_as_capture(self) -> None:
        """A capture just taken starts on the backdrop, where that was asked
        for. Nothing was edited, so nothing is said to have changed."""
        if setup_desktop.load_backdrop_always():
            self.last = setup_desktop.load_backdrop()
            self._canvas.set_backdrop(self.last)
            self._sync()

    def forget(self) -> None:
        """For another picture, which is not on one."""
        self._canvas.set_backdrop(None)
        self._sync()
        self.close()

    def remember(self) -> None:
        """The next picture starts with what this one has."""
        backdrop = self._canvas.backdrop
        if backdrop is not None and backdrop != setup_desktop.load_backdrop():
            setup_desktop.save_backdrop(backdrop)

    def _set_on(self, on: bool) -> None:
        if on:
            # As last chosen, in whichever file that was.
            self._put_on(setup_desktop.load_backdrop())
            return
        self._canvas.set_backdrop(None)
        self._sync()
        self.changed.emit()

    def _put_on(self, backdrop: Backdrop) -> None:
        self.last = backdrop
        self._canvas.set_backdrop(backdrop)
        self.remember()
        self._sync()
        self.changed.emit()

    def _on_always(self, always: bool) -> None:
        setup_desktop.save_backdrop_always(always)
        if always:
            setup_desktop.save_backdrop(self.last)

    def _sync(self) -> None:
        self.panel.show_state(self._canvas.backdrop or self.last, on=self.is_on)

    def _show(self, shown: bool) -> None:
        if shown != self.is_open():
            self.panel.setVisible(shown)
            self.place()
            self.panelMoved.emit()

    # -- where it is -----------------------------------------------------

    def place(self) -> None:
        width, height = self.panel.width(), self.panel.fitted_height()
        centre = self._canvas.width() - _EDGE - width / 2
        if self.anchor is not None:
            centre = self._canvas.mapFromGlobal(
                self.anchor.mapToGlobal(QPoint(self.anchor.width() // 2, 0))
            ).x()
        left = round(max(_EDGE, min(centre - width / 2, self._canvas.width() - _EDGE - width)))
        self.panel.setGeometry(left, self._canvas.height() - _FOOT - height, width, height)
        self.panel.point_at(centre - left)
        self.panel.raise_()
