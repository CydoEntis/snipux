"""What each key does in the recents."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QKeySequence

from .actions import Action

_CTRL = Qt.KeyboardModifier.ControlModifier
_BESIDE = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}
_ABOVE = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}
# Held with nothing.
_ACTIONS = {
    Qt.Key.Key_Return: Action.COPY,
    Qt.Key.Key_Enter: Action.COPY,
    Qt.Key.Key_E: Action.EDIT,
    Qt.Key.Key_P: Action.PIN,
    Qt.Key.Key_Delete: Action.DELETE,
    Qt.Key.Key_Backspace: Action.DELETE,
}


def pressed(overlay, event: QKeyEvent) -> bool:
    """Whether the key meant something to `overlay`."""
    key = event.key()
    if key == Qt.Key.Key_Escape:
        overlay.leave()
    elif key in _BESIDE:
        overlay.step(_BESIDE[key])
    elif key in _ABOVE:
        overlay.step_row(_ABOVE[key])
    elif event.matches(QKeySequence.StandardKey.Copy):
        overlay.copy()
    elif event.modifiers() & _CTRL:
        return _with_control(overlay, key)
    else:
        return _alone(overlay, event)
    return True


def _with_control(overlay, key: int) -> bool:
    if key == Qt.Key.Key_S:
        overlay.act(Action.SAVE)
    elif key == Qt.Key.Key_Z:
        overlay.undo_asked.emit()
    else:
        return False
    return True


def _alone(overlay, event: QKeyEvent) -> bool:
    key = event.key()
    held = event.modifiers() & ~(
        Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier
    )
    if held:
        return False
    if key == Qt.Key.Key_Return or key == Qt.Key.Key_Enter:
        overlay.copy()
    elif key in _ACTIONS:
        overlay.act(_ACTIONS[key])
    elif key == Qt.Key.Key_Space:
        overlay.toggle_preview()
    elif key == Qt.Key.Key_Insert:
        overlay.pick_current()
    elif not overlay.is_browsing:
        return False
    elif key == Qt.Key.Key_G:
        overlay.switch_view()
    elif event.text() == "/":
        overlay.search.setFocus()
    elif event.text().isprintable() and event.text().strip():
        overlay.search.begin(event.text())
    else:
        return False
    return True
