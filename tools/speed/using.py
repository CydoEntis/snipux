"""A snip taken as a person takes one: with the mouse, on what is drawn."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from .watching import spin

_LEFT, _NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton


def _send(widget: QWidget, kind: QEvent.Type, at: QPoint, button, held) -> None:
    QApplication.sendEvent(widget, QMouseEvent(
        kind, QPointF(at), QPointF(widget.mapToGlobal(at)), button, held,
        Qt.KeyboardModifier.NoModifier,
    ))


def _drag(widget: QWidget, start: QPoint, end: QPoint) -> None:
    _send(widget, QEvent.Type.MouseButtonPress, start, _LEFT, _LEFT)
    for step in range(1, 13):
        _send(widget, QEvent.Type.MouseMove, start + (end - start) * step / 12, _NONE, _LEFT)
        spin(12)
    _send(widget, QEvent.Type.MouseButtonRelease, end, _LEFT, _NONE)


def _press(control: QWidget, part: QWidget) -> None:
    """On the picture over `part`, where `control` of it is."""
    face = getattr(part, "painted", None)
    face = part if face is None or not face.is_on_show() else face
    target = control if face is part else face
    at = control.rect().center()
    at = at if face is part else control.mapTo(part, at)
    for kind, button, held in (
        (QEvent.Type.MouseMove, _NONE, _NONE),
        (QEvent.Type.MouseButtonPress, _LEFT, _LEFT),
        (QEvent.Type.MouseButtonRelease, _LEFT, _NONE),
    ):
        _send(target, kind, at, button, held)
        spin(30)
    spin(700)


def the_bars(controller, picture: Callable[[str], None]) -> dict:
    overlay = controller.overlay.window
    row = overlay.chooser.row
    _press(row.area, row)
    opened = overlay.popups.current is not None
    picture("menu")
    overlay.popups.close()
    spin(200)
    _drag(overlay, QPoint(250, 200), QPoint(760, 520))
    spin(900)
    picture("selected")
    rail = overlay.bar
    before = rail.active_tool
    _press(rail._tool_buttons["shapes"], rail)
    picked = rail.active_tool
    _drag(overlay, QPoint(320, 260), QPoint(600, 420))
    spin(500)
    picture("drawn")
    marks = len(overlay.ink.marks)
    overlay.delivery.copy_and_close()
    spin(1500)
    picture("after")
    return {"menu_opened": opened, "tool": [before, picked], "marks": marks}
