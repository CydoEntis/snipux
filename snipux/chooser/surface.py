"""What every control of the chooser is built on."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget

from snipux import glass


class _Surface(QWidget):
    """A chooser widget that clicks, and so must swallow its own presses.

    Every widget on this surface is a child of the overlay, and a Qt widget
    that leaves a mouse press unaccepted lets it propagate to its parent.
    The overlay reads a press with no selection as the start of a region
    drag -- right for the overlay, wrong for chrome sitting on top of it.
    Clicking the mode control once started a region capture instead of
    opening its menu (SNX-108). The handoff calls this the one that will
    bite: "Chrome must stop pointer propagation."

    The press stops here; the click happens on release. A release that
    lands somewhere else still arrives here, because accepting the press
    makes this widget Qt's implicit mouse grabber -- and pressing a control
    then sliding away from it is how a user says "no", so subclasses check
    `_released_inside` first.

    `hovered` is how the row borrows the hint pill to explain a control:
    Qt's own tooltips are a coin toss on an always-on-top frameless window.
    It carries the control, so one bound method can listen to them all -- a
    lambda closing over the listener would keep it alive as long as the
    control, which for a chooser without a parent is for ever.

    `glass` is what a surface paints its ground on: the frame behind it,
    blurred, under the fill (`snipux.glass`). Here, so every surface on the
    row has one to paint with.
    """

    hovered = pyqtSignal(QWidget, bool)

    # Set on a control the hint pill speaks for, so it is not described
    # twice. Where Qt's tooltip does appear -- Windows -- both were up. The
    # text stays set: the pill and a screen reader use it.
    explained_by_pill = False

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip and self.explained_by_pill:
            event.accept()
            return True
        return super().event(event)

    def __init__(self, parent=None, *, clickable: bool = True):
        super().__init__(parent)
        self.glass = glass.Glass(self)
        self._hovered = False
        self.setMouseTracking(True)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor
        )

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        self.hovered.emit(self, True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        self.hovered.emit(self, False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        event.accept()

    def _released_inside(self, event) -> bool:
        return (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        )
