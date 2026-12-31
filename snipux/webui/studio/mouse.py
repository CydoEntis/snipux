"""The mouse, from a part of the resident's to the helper's page."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent


def said(event: QMouseEvent, at: QPointF) -> dict:
    """`event`, as it is at `at` of the page."""
    return {
        "do": "mouse", "kind": event.type().value, "at": [at.x(), at.y()],
        "button": event.button().value, "buttons": event.buttons().value,
        "keys": event.modifiers().value,
    }


def heard(message: dict) -> QMouseEvent:
    at = QPointF(*message["at"])
    return QMouseEvent(
        QEvent.Type(message["kind"]), at, at, Qt.MouseButton(message["button"]),
        Qt.MouseButton(message["buttons"]), Qt.KeyboardModifier(message["keys"]),
    )
