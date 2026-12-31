"""The mouse over a painted part, handed to the page that drew it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget
from shiboken6 import Shiboken

from .studio import the_studio

if TYPE_CHECKING:
    from .painted import Painted

_MOUSE = (
    QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
    QEvent.Type.MouseButtonDblClick,
)


class Pointing:
    """A press between the controls of a part that can be dragged is the
    widget's own, and so is the mouse until it is let go."""

    def __init__(self, cover: Painted, target: QWidget):
        self._cover = cover
        self._target = target
        self.is_the_targets = False
        # What a press went to while there was no page to press.
        self._pressed: QWidget | None = None

    def passes_on(self, event: QEvent) -> bool:
        kind = event.type()
        if kind in _MOUSE:
            self._mouse(event)
        elif kind == QEvent.Type.Wheel:
            self._wheel(event)
        elif kind == QEvent.Type.Leave:
            the_studio().leave(self._cover.name)
            return False
        else:
            return False
        event.accept()
        return True

    def _mouse(self, event: QMouseEvent) -> None:
        if event.type() == QEvent.Type.MouseButtonPress:
            self._take_aim(event)
        if self.is_the_targets:
            self._give_the_target(event)
        elif self._pressed is not None:
            self._give_the_control(event)
        elif self._cover.is_live:
            the_studio().point(self._cover.name, event, event.position())
        if event.type() == QEvent.Type.MouseButtonRelease:
            self.is_the_targets = False
            self._pressed = None

    def _take_aim(self, event: QMouseEvent) -> None:
        """Whose the mouse is until it is let go. The controls under the
        picture are where they are on it, so they do for a page that is still
        starting."""
        if self._is_grip(event.position()):
            self.is_the_targets = True
            self._cover.unsetCursor()
        elif not self._cover.is_live:
            self._pressed = _deepest(self._target, event.position().toPoint(), self._cover)

    def _is_grip(self, at: QPointF) -> bool:
        under = _deepest(self._target, at.toPoint(), self._cover)
        return self._cover.has_grip and under is self._target

    def _give_the_target(self, event: QMouseEvent) -> None:
        # `childAt` would find the cover otherwise, and no bare ground.
        through = Qt.WidgetAttribute.WA_TransparentForMouseEvents
        self._cover.setAttribute(through, True)
        QApplication.sendEvent(self._target, _again(event, event.position()))
        self._cover.setAttribute(through, False)

    def _give_the_control(self, event: QMouseEvent) -> None:
        if not Shiboken.isValid(self._pressed):
            return
        at = self._pressed.mapFrom(self._target, event.position())
        QApplication.sendEvent(self._pressed, _again(event, at))

    def _wheel(self, event: QWheelEvent) -> None:
        """The control's under it, and what that does not take goes on to the
        picture: neither is the page's to know."""
        at = event.position()
        under = _deepest(self._target, at.toPoint(), self._cover)
        QApplication.sendEvent(under, QWheelEvent(
            under.mapFrom(self._target, at), event.globalPosition(),
            event.pixelDelta(), event.angleDelta(), event.buttons(), event.modifiers(),
            event.phase(), event.inverted(),
        ))


def _deepest(widget: QWidget, at: QPoint, cover: QWidget) -> QWidget:
    """What `childAt` would find, were nothing masked away."""
    for child in reversed(widget.children()):
        if not isinstance(child, QWidget) or child is cover or not child.isVisible():
            continue
        if child.geometry().contains(at):
            return _deepest(child, at - child.pos(), cover)
    return widget


def _again(event: QMouseEvent, at: QPointF) -> QMouseEvent:
    return QMouseEvent(
        event.type(), at, event.globalPosition(), event.button(), event.buttons(),
        event.modifiers(),
    )
